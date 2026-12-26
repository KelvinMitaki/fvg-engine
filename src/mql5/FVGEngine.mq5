//+------------------------------------------------------------------+
//|                                                    FVGEngine.mq5 |
//|  FVG Engine — FX Expert Advisor (rulebook v0.3.8).              |
//|  Phase 2: news gating, daily limits, execution, trade logging,   |
//|  OnTester sweep summary.                                         |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.20"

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
#include "fvg/NewsClass.mqh"
#include "fvg/Risk.mqh"
#include "fvg/Log.mqh"
#include "fvg/TradeLog.mqh"
#include "fvg/News.mqh"
#include "fvg/Engine.mqh"
#include "fvg/Execution.mqh"

//--- inputs
input group "Mode / logging"
input bool     InpDryRun                 = false;
input bool     InpLogCandidates          = true;
input bool     InpLogTrades              = true;
input string   InpLogFile                = "fvg_candidates.csv";
input string   InpTradeLogFile           = "fvg_trades.csv";
input string   InpSweepFile              = "fvg_sweep_results.csv";
input bool     InpAppendLogs             = true;
input long     InpMagic                  = 26012501;
input bool     InpVerbose                = false;
input group "Symbols / clock"
input string   InpSymbols                = "EURUSD,GBPUSD,USDCAD,USDJPY,USDCHF,NZDUSD,AUDUSD";
input int      InpServerStdOffsetMin     = 120;
input bool     InpServerEuDst            = true;
input group "HTF / definitions"
input int      InpHtfLookbackBars        = 300;
input ENUM_HTF_SCOPE InpHtfScope         = HTF_SCOPE_WITHIN_ATR;
input double   InpHtfWithinAtrK          = 1.0;
input bool     InpHtfFvgAsDol            = false;
input bool     InpRequireRetapAfterAsian = true;
input bool     InpPostDolPurgeRule       = true;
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
input double   InpRiskPerTradePct        = 0.5;
input double   InpSlAdrMultiplier        = 0.16;
input int      InpAdrLookbackDays        = 5;
input double   InpSlTolerancePips        = 1.0;
input double   InpDolMinRR               = 3.0;
input double   InpTpRR                   = 3.0;
input double   InpBeTriggerR             = 2.0;
input double   InpBeOffsetPips           = 0.0;
input int      InpMaxLossesDay           = 3;
input double   InpMaxDailyLossPct        = 1.5;
input bool     InpWinStopsDay            = true;
input group "Retracement / execution"
input int      InpRetraceExpiryBars      = 0;
input double   InpMaxSpreadPips          = 0.0;
input int      InpMaxSlippagePoints      = 20;
input group "News"
input ENUM_NEWS_SOURCE InpNewsSource     = NEWS_AUTO;
input string   InpNewsCsvFile            = "fvg_news.csv";
input ENUM_NEWS_FAIL InpNewsFailMode     = NEWS_FAIL_CLOSED;
input bool     InpFomcMorningAllowed     = true;
input bool     InpFomcSkipIfDayWin       = true;
input int      InpFomcFlatBeforeMin      = 840;
input int      InpFomcStartMin           = 871;
input int      InpFomcEndMin             = 900;
input int      InpNfpCpiPreStartMin      = 60;
input int      InpNfpCpiPreEndMin        = 300;
input int      InpNewsPreCloseMin        = 30;
input int      InpNewsPostDelayMin       = 5;
input int      InpPpiPreBlockMin         = 60;
input int      InpPostNewsM1Minutes      = 60;

//--- globals
bool g_ready = false;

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
   c.logTrades = InpLogTrades;
   c.logFile = InpLogFile;
   c.tradeLogFile = InpTradeLogFile;
   c.sweepFile = InpSweepFile;
   c.appendLogs = InpAppendLogs;
   c.magic = InpMagic;
   c.verbose = InpVerbose;

   c.htfLookbackBars = InpHtfLookbackBars;
   c.htfScope = InpHtfScope;
   c.htfWithinAtrK = InpHtfWithinAtrK;
   c.htfFvgAsDol = InpHtfFvgAsDol;
   c.requireRetapAfterAsian = InpRequireRetapAfterAsian;
   c.postDolPurgeRule = InpPostDolPurgeRule;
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

   c.riskPerTradePct = InpRiskPerTradePct;
   c.slAdrMultiplier = InpSlAdrMultiplier;
   c.adrLookbackDays = InpAdrLookbackDays;
   c.slTolerancePips = InpSlTolerancePips;
   c.dolMinRR = InpDolMinRR;
   c.tpRR = InpTpRR;
   c.beTriggerR = InpBeTriggerR;
   c.beOffsetPips = InpBeOffsetPips;
   c.maxLossesDay = InpMaxLossesDay;
   c.maxDailyLossPct = InpMaxDailyLossPct;
   c.winStopsDay = InpWinStopsDay;

   c.retraceExpiryBars = InpRetraceExpiryBars;
   c.maxSpreadPips = InpMaxSpreadPips;
   c.maxSlippagePoints = InpMaxSlippagePoints;

   c.newsSource = InpNewsSource;
   c.newsCsvFile = InpNewsCsvFile;
   c.newsFailMode = InpNewsFailMode;
   c.fomcMorningAllowed = InpFomcMorningAllowed;
   c.fomcSkipIfDayWin = InpFomcSkipIfDayWin;
   c.fomcFlatBeforeMin = InpFomcFlatBeforeMin;
   c.fomcStartMin = InpFomcStartMin;
   c.fomcEndMin = InpFomcEndMin;
   c.nfpCpiPreStartMin = InpNfpCpiPreStartMin;
   c.nfpCpiPreEndMin = InpNfpCpiPreEndMin;
   c.newsPreCloseMin = InpNewsPreCloseMin;
   c.newsPostDelayMin = InpNewsPostDelayMin;
   c.ppiPreBlockMin = InpPpiPreBlockMin;
   c.postNewsM1Minutes = InpPostNewsM1Minutes;
  }

void ProcessAllSymbols()
  {
   for(int i = 0; i < g_symbolCount; i++)
     {
      string sym = g_symbols[i];
      datetime t5 = iTime(sym, PERIOD_M5, 1);
      if(t5 > 0 && g_states[i].lastM5BarOpen != t5)
         EvaluateSymbol(sym, g_states[i]);
      datetime t1 = iTime(sym, PERIOD_M1, 1);
      if(t1 > 0 && g_states[i].lastM1BarOpen != t1)
         EvaluateSymbolM1(sym, g_states[i]);
     }
  }

void EngineTick()
  {
   if(!g_ready) return;
   ManageExecution();
   ProcessAllSymbols();
   ResolveCandidates();
  }

void WriteSweepRow()
  {
   if(g_cfg.sweepFile == "") return;
   bool fresh = false;
   ResetLastError();
   int h = FileOpen(g_cfg.sweepFile, FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
     {
      h = FileOpen(g_cfg.sweepFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
      fresh = true;
     }
   if(h == INVALID_HANDLE) return;
   if(!fresh && FileSize(h) == 0) fresh = true;
   if(fresh)
     {
      string hdr =
         "ts_utc,criterion,profit,profit_factor,equity_dd_rel_pct,recovery_factor,"
         "expected_payoff,trades,sl_adr_mult,dol_min_rr,tp_rr,be_trigger_r,"
         "risk_per_trade_pct,sl_tolerance_pips,post_news_m1_min,news_source,dry_run,"
         "adr_lookback_days,max_losses_day,max_daily_loss_pct,profit_trades,loss_trades,"
         "days_stopped,days_won,rule_version\n";
      FileWriteString(h, hdr);
     }
   else
      FileSeek(h, 0, SEEK_END);

   double profit = TesterStatistics(STAT_PROFIT);
   double profitFactor = TesterStatistics(STAT_PROFIT_FACTOR);
   double ddRel = TesterStatistics(STAT_EQUITY_DDREL_PERCENT);
   double recovery = TesterStatistics(STAT_RECOVERY_FACTOR);
   double expected = TesterStatistics(STAT_EXPECTED_PAYOFF);
   int trades = (int)TesterStatistics(STAT_TRADES);
   double criterion = (ddRel > 0.0) ? (profit / ddRel) : profit;
   if(!MathIsValidNumber(criterion)) criterion = profit;

   string line = "";
   line += CsvField(TimeToString(TimeGMT(), TIME_DATE | TIME_SECONDS)) + ",";
   line += CsvField(criterion) + ",";
   line += CsvField(profit) + ",";
   line += CsvField(profitFactor) + ",";
   line += CsvField(ddRel) + ",";
   line += CsvField(recovery) + ",";
   line += CsvField(expected) + ",";
   line += CsvField(trades) + ",";
   line += CsvField(g_cfg.slAdrMultiplier) + ",";
   line += CsvField(g_cfg.dolMinRR) + ",";
   line += CsvField(g_cfg.tpRR) + ",";
   line += CsvField(g_cfg.beTriggerR) + ",";
   line += CsvField(g_cfg.riskPerTradePct) + ",";
   line += CsvField(g_cfg.slTolerancePips) + ",";
   line += CsvField(g_cfg.postNewsM1Minutes) + ",";
   line += CsvField(NewsSourceName(g_newsSourceResolved)) + ",";
   line += CsvField(g_cfg.dryRun) + ",";
   line += CsvField(g_cfg.adrLookbackDays) + ",";
   line += CsvField(g_cfg.maxLossesDay) + ",";
   line += CsvField(g_cfg.maxDailyLossPct) + ",";
   line += CsvField((int)TesterStatistics(STAT_PROFIT_TRADES)) + ",";
   line += CsvField((int)TesterStatistics(STAT_LOSS_TRADES)) + ",";
   line += CsvField(g_statDaysStopped) + ",";
   line += CsvField(g_statDaysWon) + ",";
   line += CsvField(FVG_RULE_VERSION) + "\n";
   FileWriteString(h, line);
   FileFlush(h);
   FileClose(h);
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

   // News before logs so the init line can report source/event count.
   NewsInit();

   datetime nowNy = ServerToNy(TimeTradeServer());
   RiskInit(nowNy);
   ExecInit();
   if(g_cfg.verbose) ExecLogSymbolSpecs();

   bool tester = (bool)MQLInfoInteger(MQL_TESTER);
   bool append = tester ? false : g_cfg.appendLogs;

   if(g_cfg.logCandidates)
     {
      if(!LogOpen(g_cfg.logFile, append))
        {
         PrintFormat("FVGEngine: cannot open log %s (err %d)", g_cfg.logFile, GetLastError());
         return INIT_FAILED;
        }
     }
   if(g_cfg.logTrades && !g_cfg.dryRun)
     {
      if(!TradeLogOpen(g_cfg.tradeLogFile, append))
        {
         PrintFormat("FVGEngine: cannot open trade log %s (err %d)",
                     g_cfg.tradeLogFile, GetLastError());
         return INIT_FAILED;
        }
     }

   PrintFormat("FVGEngine init: symbols=%d dryRun=%s news=%s(%d) failMode=%s rule=%s NY=%s UTC=%s server=%s",
               g_symbolCount, g_cfg.dryRun ? "true" : "false",
               NewsSourceName(g_newsSourceResolved), g_newsCount,
               g_cfg.newsFailMode == NEWS_FAIL_CLOSED ? "closed" : "open",
               FVG_RULE_VERSION,
               TimeToString(UtcToNy(TimeGMT()), TIME_DATE | TIME_SECONDS),
               TimeToString(TimeGMT(), TIME_DATE | TIME_SECONDS),
               TimeToString(TimeTradeServer(), TIME_DATE | TIME_SECONDS));
   if(g_newsLoadError != "")
      PrintFormat("FVGEngine: news load issue: %s", g_newsLoadError);

   g_ready = true;
   if(!tester)
      EventSetTimer(1);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   g_ready = false;
   EventKillTimer();
   LogClose();
   TradeLogClose();
  }

void OnTick()
  {
   EngineTick();
  }

void OnTimer()
  {
   EngineTick();
  }

double OnTester()
  {
   WriteSweepRow();
   double profit = TesterStatistics(STAT_PROFIT);
   double ddRel = TesterStatistics(STAT_EQUITY_DDREL_PERCENT);
   double criterion = (ddRel > 0.0) ? (profit / ddRel) : profit;
   if(!MathIsValidNumber(criterion)) criterion = profit;
   return criterion;
  }
//+------------------------------------------------------------------+
