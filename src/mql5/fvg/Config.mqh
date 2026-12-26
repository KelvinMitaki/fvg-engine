//+------------------------------------------------------------------+
//|  FVG Engine — runtime configuration (defaults = rulebook v0.3.8) |
//+------------------------------------------------------------------+
#ifndef FVG_CONFIG_MQH
#define FVG_CONFIG_MQH

#include "Types.mqh"

struct EaConfig
  {
   // --- mode / logging
   bool               dryRun;
   bool               logCandidates;
   bool               logTrades;
   string             logFile;
   string             tradeLogFile;
   string             sweepFile;
   bool               appendLogs;
   long               magic;
   int                maxOpenPositions;
   // --- risk / daily limits
   double             riskPerTradePct;
   int                maxLossesDay;
   double             maxDailyLossPct;
   bool               winStopsDay;
   bool               beCountsAsLoss;
   bool               nonTpProfitStopsDay;
   double             tpRR;
   double             beTriggerR;
   double             beOffsetPips;
   // --- definitions
   bool               fvgRequireSameColour;
   ENUM_FVG_BOUNDS    fvgZoneBounds;
   int                fvgMinGapTicks;
   bool               fvgExcludeSessionGap;
   int                mssPivotSideBars;
   double             slBufferPips;
   ENUM_OB_RANK       obRank;
   ENUM_OB_WINDOW     obWindowStart;
   ENUM_WICK_POLICY   wickPolicy;
   // --- HTF
   int                htfLookbackBars;
   ENUM_HTF_SCOPE     htfScope;
   double             htfWithinAtrK;
   bool               htfFvgAsDol;         // include untaken opposing HTF FVG as DOL candidate
   bool               requireRetapAfterAsian; // ignore HTF FVG touch episodes starting in Asia
   bool               postDolPurgeRule;    // after DOL purge require a fresh HTF FVG formed after purge
   // --- DOL
   double             dolMinRR;
   bool               dolHitCloseOnly;
   // --- entry
   ENUM_ENTRY_FVG_WINDOW entryFvgWindow;
   bool               enableV1;
   bool               enableV2;
   bool               enableV3;
   double             noiseErThreshold;
   int                noiseLookbackBars;
   // --- SL sizing
   int                adrLookbackDays;
   double             slAdrMultiplier;
   double             slTolerancePips;
   // --- retracement / re-entry
   ENUM_RETRACE_MODE  retraceMode;
   int                retraceExpiryBars;
   bool               reentryOldMssAllowed;
   // --- sessions / news
   bool               sessionEndInclusive;
   bool               fomcMorningAllowed;
   bool               fomcSkipIfDayWin;
   int                fomcFlatBeforeMin;   // 14:00 NY
   int                fomcStartMin;        // 14:31 NY
   int                fomcEndMin;          // 15:00 NY
   int                nfpCpiPreStartMin;   // 01:00 NY
   int                nfpCpiPreEndMin;     // 05:00 NY
   int                newsPreCloseMin;     // 30
   int                newsPostDelayMin;    // 5
   int                ppiPreBlockMin;      // 60
   int                postNewsM1Minutes;   // 60: M1 window after NFP/CPI/PPI release
   ENUM_NEWS_SOURCE   newsSource;
   string             newsCsvFile;
   ENUM_NEWS_FAIL     newsFailMode;
   // --- execution / misc
   double             maxSpreadPips;       // 0 = no spread guard
   int                maxSlippagePoints;
   bool               verbose;
  };

void InitConfig(EaConfig &c)
  {
   c.dryRun = true;
   c.logCandidates = true;
   c.logTrades = true;
   c.logFile = "fvg_candidates.csv";
   c.tradeLogFile = "fvg_trades.csv";
   c.sweepFile = "fvg_sweep_results.csv";
   c.appendLogs = true;
   c.magic = 26012501;
   c.maxOpenPositions = 1;

   c.riskPerTradePct = 0.5;
   c.maxLossesDay = 3;
   c.maxDailyLossPct = 1.5;
   c.winStopsDay = true;
   c.beCountsAsLoss = false;
   c.nonTpProfitStopsDay = false;
   c.tpRR = 3.0;
   c.beTriggerR = 2.0;
   c.beOffsetPips = 0.0;

   c.fvgRequireSameColour = false;
   c.fvgZoneBounds = FVG_WICK;
   c.fvgMinGapTicks = 0;
   c.fvgExcludeSessionGap = true;
   c.mssPivotSideBars = 1;
   c.slBufferPips = 0.0;
   c.obRank = OB_RANK_BODY;
   c.obWindowStart = OB_WINDOW_HTF_TAP;
   c.wickPolicy = WICK_CLOSED_BARS;

   c.htfLookbackBars = 300;
   c.htfScope = HTF_SCOPE_WITHIN_ATR;
   c.htfWithinAtrK = 1.0;
   c.htfFvgAsDol = false;
   c.requireRetapAfterAsian = true;
   c.postDolPurgeRule = true;

   c.dolMinRR = 3.0;
   c.dolHitCloseOnly = false;

   c.entryFvgWindow = EFVG_SINCE_HTF_TAP;
   c.enableV1 = true;
   c.enableV2 = true;
   c.enableV3 = false;
   c.noiseErThreshold = 0.30;
   c.noiseLookbackBars = 24;

   c.adrLookbackDays = 5;
   c.slAdrMultiplier = 0.16;
   c.slTolerancePips = 1.0;

   c.retraceMode = RTRACE_LIMIT;
   c.retraceExpiryBars = 0;
   c.reentryOldMssAllowed = true;

   c.sessionEndInclusive = false;
   c.fomcMorningAllowed = true;
   c.fomcSkipIfDayWin = true;
   c.fomcFlatBeforeMin = 840;
   c.fomcStartMin = 871;
   c.fomcEndMin = 900;
   c.nfpCpiPreStartMin = 60;
   c.nfpCpiPreEndMin = 300;
   c.newsPreCloseMin = 30;
   c.newsPostDelayMin = 5;
   c.ppiPreBlockMin = 60;
   c.postNewsM1Minutes = 60;
   c.newsSource = NEWS_AUTO;
   c.newsCsvFile = "fvg_news.csv";
   c.newsFailMode = NEWS_FAIL_CLOSED;

   c.maxSpreadPips = 0.0;
   c.maxSlippagePoints = 20;
   c.verbose = false;
  }

EaConfig g_cfg;

#endif // FVG_CONFIG_MQH
