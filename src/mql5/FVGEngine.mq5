//+------------------------------------------------------------------+
//|                                                    FVGEngine.mq5 |
//|  FVG Engine — FX Expert Advisor (rulebook v0.3.2).              |
//|  Phase 1: signal detection + candidate CSV logging (dry run).    |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"

#include "fvg/Types.mqh"
#include "fvg/Utils.mqh"
#include "fvg/NyTime.mqh"
#include "fvg/Sessions.mqh"
#include "fvg/Config.mqh"
#include "fvg/Bars.mqh"
#include "fvg/Fvg.mqh"
#include "fvg/Mss.mqh"
#include "fvg/Ob.mqh"
#include "fvg/Dol.mqh"
#include "fvg/Log.mqh"
#include "fvg/Engine.mqh"

//--- inputs
input group "Mode / logging"
input bool     InpDryRun                 = true;
input bool     InpLogCandidates          = true;
input string   InpLogFile                = "fvg_candidates.csv";
input bool     InpVerbose                = false;
input group "Symbols / clock"
input string   InpSymbols                = "EURUSD,GBPUSD,USDCAD,USDJPY,USDCHF,NZDUSD,AUDUSD";
input int      InpServerStdOffsetMin     = 120;
input bool     InpServerEuDst            = true;
input group "HTF / definitions"
input int      InpHtfLookbackBars        = 300;
input ENUM_WICK_POLICY InpHtfWickPolicy  = WICK_CLOSED_BARS;
input bool     InpFvgRequireSameColour   = false;
input ENUM_FVG_BOUNDS InpFvgZoneBounds   = FVG_WICK;
input int      InpFvgMinGapTicks         = 0;
input bool     InpFvgExcludeSessionGap   = true;
input int      InpMssPivotSideBars       = 1;
input ENUM_OB_RANK InpObRank             = OB_RANK_BODY;
input ENUM_OB_WINDOW InpObWindowStart    = OB_WINDOW_HTF_TAP;
input double   InpSlBufferPips           = 0.0;
input group "Entry variants"
input bool     InpEnableV1               = true;
input bool     InpEnableV2               = true;
input bool     InpEnableV3               = false;
input ENUM_ENTRY_FVG_WINDOW InpEntryFvgWindow = EFVG_SINCE_HTF_TAP;
input double   InpNoiseErThreshold       = 0.30;
input group "Risk / SL / TP"
input double   InpSlAdrMultiplier        = 0.16;
input int      InpAdrLookbackDays        = 5;
input double   InpSlTolerancePips        = 1.0;
input double   InpDolMinRR               = 3.0;
input double   InpTpRR                   = 3.0;
input double   InpBeTriggerR             = 2.0;
input double   InpBeOffsetPips           = 0.0;

//--- globals
EaConfig  g_cfg;
string    g_symbols[];
SymState  g_states[];
int       g_symbolCount = 0;
bool      g_ready = false;

int ParseSymbols(const string csv)
  {
   string parts[];
   int n = StringSplit(csv, ',', parts);
   ArrayFree(g_symbols);
   for(int i = 0; i < n; i++)
     {
      string s = parts[i];
      StringTrimLeft(s);
      StringTrimRight(s);
      if(s == "") continue;
      if(!SymbolSelect(s, true))
        {
         PrintFormat("FVGEngine: symbol %s not available/selectable, skipped", s);
         continue;
        }
      int k = ArraySize(g_symbols);
      ArrayResize(g_symbols, k + 1);
      g_symbols[k] = s;
     }
   return ArraySize(g_symbols);
  }

void ApplyInputs(EaConfig &c)
  {
   c.dryRun = InpDryRun;
   c.logCandidates = InpLogCandidates;
   c.logFile = InpLogFile;
   c.verbose = InpVerbose;
   c.htfLookbackBars = InpHtfLookbackBars;
   c.wickPolicy = InpHtfWickPolicy;
   c.fvgRequireSameColour = InpFvgRequireSameColour;
   c.fvgZoneBounds = InpFvgZoneBounds;
   c.fvgMinGapTicks = InpFvgMinGapTicks;
   c.fvgExcludeSessionGap = InpFvgExcludeSessionGap;
   c.mssPivotSideBars = InpMssPivotSideBars;
   c.obRank = InpObRank;
   c.obWindowStart = InpObWindowStart;
   c.slBufferPips = InpSlBufferPips;
   c.enableV1 = InpEnableV1;
   c.enableV2 = InpEnableV2;
   c.enableV3 = InpEnableV3;
   c.entryFvgWindow = InpEntryFvgWindow;
   c.noiseErThreshold = InpNoiseErThreshold;
   c.slAdrMultiplier = InpSlAdrMultiplier;
   c.adrLookbackDays = InpAdrLookbackDays;
   c.slTolerancePips = InpSlTolerancePips;
   c.dolMinRR = InpDolMinRR;
   c.tpRR = InpTpRR;
   c.beTriggerR = InpBeTriggerR;
   c.beOffsetPips = InpBeOffsetPips;
  }

void ProcessAllSymbols()
  {
   if(!g_ready) return;
   for(int i = 0; i < g_symbolCount; i++)
     {
      datetime t = iTime(g_symbols[i], PERIOD_M5, 1);
      if(t <= 0) continue;
      if(g_states[i].lastM5BarOpen == t) continue;
      EvaluateSymbol(g_symbols[i], g_states[i]);
     }
  }

int OnInit()
  {
   InitConfig(g_cfg);
   ApplyInputs(g_cfg);
   NyTimeInit(InpServerStdOffsetMin, InpServerEuDst);

   g_symbolCount = ParseSymbols(InpSymbols);
   if(g_symbolCount <= 0)
     {
      Print("FVGEngine: no valid symbols configured");
      return INIT_FAILED;
     }
   ArrayResize(g_states, g_symbolCount);
   for(int i = 0; i < g_symbolCount; i++)
      InitSymState(g_states[i], g_symbols[i]);

   if(g_cfg.logCandidates)
     {
      if(!LogOpen(g_cfg.logFile))
        {
         PrintFormat("FVGEngine: cannot open log %s (err %d)", g_cfg.logFile, GetLastError());
         return INIT_FAILED;
        }
     }

   PrintFormat("FVGEngine init: symbols=%d dryRun=%s rule=%s NY=%s UTC=%s server=%s",
               g_symbolCount, g_cfg.dryRun ? "true" : "false", FVG_RULE_VERSION,
               TimeToString(UtcToNy(TimeGMT()), TIME_DATE | TIME_SECONDS),
               TimeToString(TimeGMT(), TIME_DATE | TIME_SECONDS),
               TimeToString(TimeTradeServer(), TIME_DATE | TIME_SECONDS));

   g_ready = true;
   if(!MQLInfoInteger(MQL_TESTER))
      EventSetTimer(1);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   g_ready = false;
   EventKillTimer();
   LogClose();
  }

void OnTick()
  {
   ProcessAllSymbols();
  }

void OnTimer()
  {
   ProcessAllSymbols();
  }
//+------------------------------------------------------------------+
