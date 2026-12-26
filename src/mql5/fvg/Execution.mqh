//+------------------------------------------------------------------+
//|  FVG Engine — order execution, position management, trade log     |
//|  (RULES §6.3, §6.5, §7, §9, §10).                                 |
//+------------------------------------------------------------------+
#ifndef FVG_EXECUTION_MQH
#define FVG_EXECUTION_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "NyTime.mqh"
#include "Config.mqh"
#include "News.mqh"
#include "Risk.mqh"
#include "Log.mqh"
#include "TradeLog.mqh"
#include "Engine.mqh"

struct PendingMeta
  {
   bool             active;
   string           symbol;
   int              dir;
   long             orderTicket;
   double           limitPrice;
   double           sl;
   double           tp;
   double           lot;
   double           riskAmount;
   double           plannedSlPips;
   datetime         placedServer;
   int              mssTf;
   int              fvgTf;
   ENUM_TIMEFRAMES  setupTf;
   datetime         setupFormTime;
   double           setupTop;
   double           setupBottom;
   datetime         setupTapTime;
   string           score;
   string           newsState;
   string           newsEvents;
   string           reason;
   bool             fromPreWin;
  };

struct ActivePosMeta
  {
   bool     active;
   string   symbol;
   int      dir;
   long     positionId;
   double   entryPrice;
   double   initialSl;
   double   sl;
   double   tp;
   double   lot;
   double   riskAmount;
   double   riskDist;
   double   riskPct;
   double   plannedSlPips;
   bool     beMoved;
   datetime openServer;
   string   entryType;
   long     orderTicket;
   string   score;
   string   newsState;
   string   newsEvents;
   bool     closeRequested;
   string   closeReason;
   string   closeDetail;
  };

PendingMeta    g_pending;
ActivePosMeta  g_pos;

int ExecFindSymbolIndex(const string sym)
  {
   for(int i = 0; i < g_symbolCount; i++)
      if(g_symbols[i] == sym) return i;
   return -1;
  }

void ExecInit()
  {
   g_pending.active = false;
   g_pending.orderTicket = 0;
   g_pending.symbol = "";
   g_pending.dir = 0;
   g_pos.active = false;
   g_pos.positionId = 0;
   g_pos.symbol = "";
   g_pos.dir = 0;
   g_pos.beMoved = false;
   g_pos.closeRequested = false;
   g_pos.closeReason = "";
   g_pos.closeDetail = "";
  }

void ExecLogSymbolSpecs()
  {
   for(int i = 0; i < g_symbolCount; i++)
     {
      string sym = g_symbols[i];
      PrintFormat("FVGSpec %s: digits=%d point=%.6f tickSize=%.6f tickVal=%.5f volMin=%.2f volStep=%.2f volMax=%.2f stops=%d freeze=%d fillMode=%d",
                  sym,
                  (int)SymbolInfoInteger(sym, SYMBOL_DIGITS),
                  SymbolInfoDouble(sym, SYMBOL_POINT),
                  SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE),
                  SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE),
                  SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN),
                  SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP),
                  SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX),
                  (int)SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL),
                  (int)SymbolInfoInteger(sym, SYMBOL_TRADE_FREEZE_LEVEL),
                  (int)SymbolInfoInteger(sym, SYMBOL_FILLING_MODE));
     }
  }

bool IsTradeSuccess(const uint retcode)
  {
   return (retcode == TRADE_RETCODE_DONE || retcode == TRADE_RETCODE_PLACED ||
           retcode == TRADE_RETCODE_DONE_PARTIAL);
  }

// Send with automatic filling-mode fallback (FX symbols differ by broker).
bool SendOrderWithRetry(MqlTradeRequest &req, MqlTradeResult &res)
  {
   ZeroMemory(res);
   ENUM_ORDER_TYPE_FILLING first = req.type_filling;
   if(OrderSend(req, res))
     {
      if(IsTradeSuccess(res.retcode)) return true;
     }
   if(res.retcode == TRADE_RETCODE_INVALID_FILL)
     {
      ENUM_ORDER_TYPE_FILLING alts[3] = {ORDER_FILLING_RETURN, ORDER_FILLING_FOK, ORDER_FILLING_IOC};
      for(int i = 0; i < 3; i++)
        {
         if(alts[i] == first) continue;
         req.type_filling = alts[i];
         ZeroMemory(res);
         if(OrderSend(req, res) && IsTradeSuccess(res.retcode)) return true;
         if(res.retcode != TRADE_RETCODE_INVALID_FILL) break;
        }
     }
   return false;
  }

ENUM_ORDER_TYPE_FILLING MarketFilling(const string sym)
  {
   long fm = SymbolInfoInteger(sym, SYMBOL_FILLING_MODE);
   if((fm & SYMBOL_FILLING_FOK) != 0) return ORDER_FILLING_FOK;
   if((fm & SYMBOL_FILLING_IOC) != 0) return ORDER_FILLING_IOC;
   return ORDER_FILLING_RETURN;
  }

string RetcodeText(const uint rc)
  {
   return "retcode=" + IntegerToString((int)rc);
  }

// Scan open positions for one owned by this EA (magic filter).
bool FindMagicPosition(long &ticket, string &sym, int &dir, double &vol,
                       double &price, double &sl, double &tp, datetime &openTime)
  {
   int total = PositionsTotal();
   for(int i = 0; i < total; i++)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(!PositionSelectByTicket(t)) continue;
      if(PositionGetInteger(POSITION_MAGIC) != g_cfg.magic) continue;
      ticket = (long)t;
      sym = PositionGetString(POSITION_SYMBOL);
      dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      vol = PositionGetDouble(POSITION_VOLUME);
      price = PositionGetDouble(POSITION_PRICE_OPEN);
      sl = PositionGetDouble(POSITION_SL);
      tp = PositionGetDouble(POSITION_TP);
      openTime = (datetime)PositionGetInteger(POSITION_TIME);
      return true;
     }
   return false;
  }

// ------------------------------------------------------------------
// Trade log helpers
// ------------------------------------------------------------------
void TradeLogEvent(const string ev, const datetime tsServer, const string sym, const int dir,
                   const long ticket, const long orderTicket, const string entryType,
                   const double lot, const double price, const double sl, const double tp,
                   const double entryPrice, const double slPips, const double plannedSlPips,
                   const double riskAmount, const double riskPct, const double rMultiple,
                   const double pnl, const string exitReason, const string score,
                   const string newsState, const string newsEvents, const string notes)
  {
   if(!g_cfg.logTrades) return;
   TradeLogRecord t;
   InitTradeLogRecord(t);
   t.tsServer = tsServer;
   t.eventName = ev;
   t.symbol = sym;
   t.direction = DirName(dir);
   t.ticket = ticket;
   t.orderTicket = orderTicket;
   t.entryType = entryType;
   t.lot = lot;
   t.price = price;
   t.sl = sl;
   t.tp = tp;
   t.entryPrice = entryPrice;
   t.slPips = slPips;
   t.plannedSlPips = plannedSlPips;
   t.riskAmount = riskAmount;
   t.riskPct = riskPct;
   t.rMultiple = rMultiple;
   t.pnl = pnl;
   t.exitReason = exitReason;
   t.score = score;
   t.newsState = newsState;
   t.newsEvents = newsEvents;
   t.notes = notes;
   TradeLogWrite(t);
  }

// ------------------------------------------------------------------
// Candidate log helpers
// ------------------------------------------------------------------
void CandidateReject(LogRecord &r, const string reason, const string detail = "")
  {
   r.decision = "REJECT";
   r.reason = reason;
   r.execAction = "REJECT";
   r.execReason = (detail != "") ? (reason + ":" + detail) : reason;
  }

void OpenMarketCandidate(ExecCandidate &c, LogRecord &r, const datetime nowSrv,
                         const bool retraceImmediate)
  {
   string sym = c.symbol;
   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;

   double spread = CurrentSpreadPips(sym);
   r.spreadPips = NumStr(spread, 2);
   if(g_cfg.maxSpreadPips > 0.0 && spread > g_cfg.maxSpreadPips)
     {
      CandidateReject(r, "SPREAD_TOO_WIDE", DoubleToString(spread, 2));
      return;
     }

   double ask = AskPrice(sym), bid = BidPrice(sym);
   if(ask <= 0.0 || bid <= 0.0)
     {
      CandidateReject(r, "NO_PRICE");
      return;
     }
   double entry = NormalizePrice(sym, c.dir > 0 ? ask : bid);
   double sl = NormalizePrice(sym, c.sl);
   double riskDist = (c.dir > 0) ? (entry - sl) : (sl - entry);
   if(riskDist <= 0.0)
     {
      CandidateReject(r, "SL_WRONG_SIDE");
      return;
     }
   if(c.dolPrice > 0.0)
     {
      bool dolHit = (c.dir > 0) ? (entry >= c.dolPrice) : (entry <= c.dolPrice);
      if(dolHit)
        {
         CandidateReject(r, "DOL_REACHED_AT_FILL");
         return;
        }
      double roomR = ((c.dir > 0) ? (c.dolPrice - entry) : (entry - c.dolPrice)) / riskDist;
      if(roomR < g_cfg.dolMinRR)
        {
         CandidateReject(r, "DOL_ROOM_AT_FILL", NumStr(roomR, 3));
         return;
        }
     }

   double tp = NormalizePrice(sym, entry + c.dir * g_cfg.tpRR * riskDist);
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   long stopsPts = SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL);
   double minDist = (double)stopsPts * point;
   if(minDist > 0.0 && (riskDist < minDist || MathAbs(tp - entry) < minDist))
     {
      CandidateReject(r, "STOPS_LEVEL");
      return;
     }

   double riskAmount = 0.0;
   string reason = "";
   double lot = RiskCalcLots(sym, entry, sl, c.dir > 0, riskAmount, reason);
   if(lot <= 0.0)
     {
      CandidateReject(r, "LOT_FAILED", reason);
      return;
     }

   MqlTradeRequest req;
   MqlTradeResult res;
   ZeroMemory(req);
   req.action = TRADE_ACTION_DEAL;
   req.symbol = sym;
   req.volume = lot;
   req.type = (c.dir > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   req.price = entry;
   req.sl = sl;
   req.tp = tp;
   req.deviation = (ulong)g_cfg.maxSlippagePoints;
   req.magic = (ulong)g_cfg.magic;
   req.comment = (retraceImmediate ? "FVG retrace now" : "FVG market");
   req.type_filling = MarketFilling(sym);
   req.type_time = ORDER_TIME_GTC;

   if(!SendOrderWithRetry(req, res))
     {
      CandidateReject(r, "ORDER_FAILED", RetcodeText(res.retcode));
      PrintFormat("FVGExec: market order failed %s %s %s", sym, DirName(c.dir), RetcodeText(res.retcode));
      return;
     }

   // Fetch resulting position (ticket/actual fill) from terminal.
   long posTicket = 0;
   string posSym = "";
   int posDir = 0;
   double posVol = 0, posPrice = 0, posSl = 0, posTp = 0;
   datetime posTime = nowSrv;
   bool havePos = FindMagicPosition(posTicket, posSym, posDir, posVol, posPrice, posSl, posTp, posTime);
   double fillPrice = havePos ? posPrice : ((res.price > 0.0) ? res.price : entry);
   double fillVol = havePos ? posVol : lot;
   double expRiskAmount = RiskAmountFor(sym, fillPrice, sl, fillVol);
   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   double riskPct = (equity > 0.0) ? expRiskAmount / equity * 100.0 : 0.0;

   g_pos.active = true;
   g_pos.symbol = sym;
   g_pos.dir = c.dir;
   g_pos.positionId = havePos ? posTicket : (long)res.order;
   g_pos.entryPrice = fillPrice;
   g_pos.initialSl = sl;
   g_pos.sl = havePos ? posSl : sl;
   g_pos.tp = havePos ? posTp : tp;
   g_pos.lot = fillVol;
   g_pos.riskAmount = expRiskAmount;
   g_pos.riskDist = MathAbs(fillPrice - sl);
   g_pos.riskPct = riskPct;
   g_pos.plannedSlPips = c.plannedSl / pip;
   g_pos.beMoved = false;
   g_pos.openServer = havePos ? posTime : nowSrv;
   g_pos.entryType = retraceImmediate ? "MARKET_RETRACE" : "MARKET";
   g_pos.orderTicket = (long)res.order;
   g_pos.score = NumStr(c.score, 4);
   g_pos.newsState = c.newsState;
   g_pos.newsEvents = c.newsEvents;
   g_pos.closeRequested = false;
   g_pos.closeReason = "";
   g_pos.closeDetail = "";

   r.execAction = retraceImmediate ? "OPENED_MARKET_RETRACE" : "OPENED_MARKET";
   r.execReason = "OK";
   r.lot = DoubleToString(fillVol, 2);
   r.ticket = IntegerToString((long)g_pos.positionId);
   r.spreadPips = NumStr(spread, 2);

   TradeLogEvent("OPEN", nowSrv, sym, c.dir, g_pos.positionId, g_pos.orderTicket,
                 g_pos.entryType, fillVol, fillPrice, sl, tp, fillPrice,
                 MathAbs(fillPrice - sl) / pip, c.plannedSl / pip, expRiskAmount, riskPct,
                 EMPTY_VALUE, EMPTY_VALUE, "", NumStr(c.score, 4), c.newsState, c.newsEvents,
                 "reason=" + r.reason);
  }

void PlaceLimitCandidate(ExecCandidate &c, LogRecord &r, const datetime nowSrv)
  {
   string sym = c.symbol;
   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;

   double spread = CurrentSpreadPips(sym);
   r.spreadPips = NumStr(spread, 2);
   double ask = AskPrice(sym), bid = BidPrice(sym);
   if(ask <= 0.0 || bid <= 0.0)
     {
      CandidateReject(r, "NO_PRICE");
      return;
     }
   double limit = NormalizePrice(sym, c.limitPrice);
   // Price already at/through the retracement level -> enter at market (better/equal).
   if((c.dir > 0 && limit >= ask) || (c.dir < 0 && limit <= bid))
     {
      r.notes = r.notes + (r.notes != "" ? ";" : "") + "retrace_immediate=1";
      OpenMarketCandidate(c, r, nowSrv, true);
      return;
     }

   double sl = NormalizePrice(sym, c.sl);
   double riskDist = (c.dir > 0) ? (limit - sl) : (sl - limit);
   if(riskDist <= 0.0)
     {
      CandidateReject(r, "SL_WRONG_SIDE");
      return;
     }
   double tp = NormalizePrice(sym, limit + c.dir * g_cfg.tpRR * riskDist);
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   long stopsPts = SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL);
   double minDist = (double)stopsPts * point;
   if(minDist > 0.0 && (riskDist < minDist || MathAbs(tp - limit) < minDist))
     {
      CandidateReject(r, "STOPS_LEVEL");
      return;
     }

   double riskAmount = 0.0;
   string reason = "";
   double lot = RiskCalcLots(sym, limit, sl, c.dir > 0, riskAmount, reason);
   if(lot <= 0.0)
     {
      CandidateReject(r, "LOT_FAILED", reason);
      return;
     }

   MqlTradeRequest req;
   MqlTradeResult res;
   ZeroMemory(req);
   req.action = TRADE_ACTION_PENDING;
   req.symbol = sym;
   req.volume = lot;
   req.type = (c.dir > 0) ? ORDER_TYPE_BUY_LIMIT : ORDER_TYPE_SELL_LIMIT;
   req.price = limit;
   req.sl = sl;
   req.tp = tp;
   req.magic = (ulong)g_cfg.magic;
   req.comment = "FVG retracement";
   req.type_time = ORDER_TIME_GTC;
   req.type_filling = ORDER_FILLING_RETURN;

   if(!SendOrderWithRetry(req, res))
     {
      CandidateReject(r, "ORDER_FAILED", RetcodeText(res.retcode));
      PrintFormat("FVGExec: limit order failed %s %s %s", sym, DirName(c.dir), RetcodeText(res.retcode));
      return;
     }

   g_pending.active = true;
   g_pending.symbol = sym;
   g_pending.dir = c.dir;
   g_pending.orderTicket = (long)res.order;
   g_pending.limitPrice = limit;
   g_pending.sl = sl;
   g_pending.tp = tp;
   g_pending.lot = lot;
   g_pending.riskAmount = riskAmount;
   g_pending.plannedSlPips = c.plannedSl / pip;
   g_pending.placedServer = nowSrv;
   g_pending.mssTf = c.mssTf;
   g_pending.fvgTf = c.fvgTf;
   g_pending.setupTf = (ENUM_TIMEFRAMES)c.setupTf;
   g_pending.setupFormTime = c.setupFormTime;
   g_pending.setupTop = c.setupTop;
   g_pending.setupBottom = c.setupBottom;
   g_pending.setupTapTime = c.setupTapTime;
   g_pending.score = NumStr(c.score, 4);
   g_pending.newsState = c.newsState;
   g_pending.newsEvents = c.newsEvents;
   g_pending.reason = r.reason;
   g_pending.fromPreWin = c.preWin;

   r.execAction = "PLACED_LIMIT";
   r.execReason = "OK";
   r.lot = DoubleToString(lot, 2);
   r.ticket = IntegerToString(g_pending.orderTicket);
   r.spreadPips = NumStr(spread, 2);

   TradeLogEvent("PLACE_LIMIT", nowSrv, sym, c.dir, g_pending.orderTicket,
                 g_pending.orderTicket, "LIMIT", lot, limit, sl, tp,
                 EMPTY_VALUE, riskDist / pip, c.plannedSl / pip, riskAmount,
                 (AccountInfoDouble(ACCOUNT_EQUITY) > 0 ? riskAmount / AccountInfoDouble(ACCOUNT_EQUITY) * 100.0 : 0.0),
                 EMPTY_VALUE, EMPTY_VALUE, "", NumStr(c.score, 4), c.newsState, c.newsEvents,
                 "case=" + r.retraceCase + ";reason=" + r.reason);
  }

// ------------------------------------------------------------------
// Resolve candidates: group by trigger bar close, apply gate, rank
// simultaneous candidates by score (ENT-7), execute the best.
// ------------------------------------------------------------------
void ExecuteCandidate(ExecCandidate &c, LogRecord &r, const datetime nowSrv)
  {
   if(g_cfg.dryRun)
     {
      r.execAction = c.enterNow ? "DRY_RUN_MARKET" : "DRY_RUN_LIMIT";
      r.execReason = "OK";
      if(!c.enterNow) r.ticket = "";
      return;
     }
   if(g_pos.active)
     {
      CandidateReject(r, "ACCOUNT_BUSY", "POSITION_OPEN:" + g_pos.symbol);
      return;
     }
   if(g_pending.active)
     {
      CandidateReject(r, "ACCOUNT_BUSY", "PENDING_ACTIVE:" + g_pending.symbol);
      return;
     }
   if(c.enterNow)
      OpenMarketCandidate(c, r, nowSrv, false);
   else
      PlaceLimitCandidate(c, r, nowSrv);
  }

void ResolveGroup(const int &idxs[], const int count)
  {
   int eligible[];
   bool ok[];
   ArrayResize(eligible, count);
   ArrayResize(ok, count);
   int ne = 0;

   for(int k = 0; k < count; k++)
     {
      int q = idxs[k];
      ExecCandidate c = g_candQueue[q];
      LogRecord r = g_candLogs[q];
      datetime trigNy = ServerToNy(c.triggerServer);

      string gateReason = "", gateDetail = "";
      bool allowed = NewsEntryAllowed(c.symbol, trigNy, g_day.dayWin, gateReason, gateDetail);
      if(!allowed)
        {
         CandidateReject(r, gateReason, gateDetail);
         r.newsState = gateReason;
         LogWrite(r);
         ok[k] = false;
         continue;
        }
      if(g_day.stopped)
        {
         CandidateReject(r, "DAILY_STOPPED", g_day.stopReason);
         LogWrite(r);
         ok[k] = false;
         continue;
        }
      if(g_pos.active || g_pending.active)
        {
         CandidateReject(r, "ACCOUNT_BUSY",
                         g_pos.active ? ("POSITION_OPEN:" + g_pos.symbol)
                                      : ("PENDING_ACTIVE:" + g_pending.symbol));
         LogWrite(r);
         ok[k] = false;
         continue;
        }
      ok[k] = true;
      eligible[ne++] = q;
     }

   if(ne <= 0) return;

   // Rank by movement score descending; deterministic symbol tie-break.
   int bestK = 0;
   for(int k = 1; k < ne; k++)
     {
      ExecCandidate a = g_candQueue[eligible[k]];
      ExecCandidate b = g_candQueue[eligible[bestK]];
      if(a.score > b.score ||
         (MathAbs(a.score - b.score) < 1e-12 && StringCompare(a.symbol, b.symbol) < 0))
         bestK = k;
     }

   int bestQ = eligible[bestK];
   ExecCandidate bestC = g_candQueue[bestQ];
   LogRecord bestR = g_candLogs[bestQ];
   datetime nowSrv = TimeTradeServer();
   ExecuteCandidate(bestC, bestR, nowSrv);
   LogWrite(bestR);

   for(int k = 0; k < ne; k++)
     {
      if(k == bestK) continue;
      int q = eligible[k];
      LogRecord r = g_candLogs[q];
      CandidateReject(r, "LOST_RANKING", "winner=" + bestC.symbol + ":" + NumStr(bestC.score, 4));
      LogWrite(r);
     }
  }

void ResolveCandidates()
  {
   int n = g_candCount;
   if(n <= 0) return;
   bool done[];
   ArrayResize(done, n);
   for(int i = 0; i < n; i++) done[i] = false;

   for(int processed = 0; processed < n; processed++)
     {
      datetime minT = 0;
      bool hasMin = false;
      for(int i = 0; i < n; i++)
        {
         if(done[i]) continue;
         datetime t = g_candQueue[i].triggerServer;
         if(!hasMin || t < minT)
           {
            minT = t;
            hasMin = true;
           }
        }
      if(!hasMin) break;
      int idxs[];
      int cnt = 0;
      ArrayResize(idxs, n);
      for(int i = 0; i < n; i++)
        {
         if(done[i]) continue;
         if(g_candQueue[i].triggerServer == minT)
           {
            idxs[cnt++] = i;
            done[i] = true;
           }
        }
      if(cnt > 0) ResolveGroup(idxs, cnt);
     }

   g_candCount = 0;
   ArrayFree(g_candQueue);
   ArrayFree(g_candLogs);
  }

// ------------------------------------------------------------------
// Position close handling
// ------------------------------------------------------------------
bool IsBeClosePrice(const string sym, const int dir, const double entry, const double closePrice)
  {
   double pip = PipSize(sym);
   if(pip <= 0.0) pip = SymbolInfoDouble(sym, SYMBOL_POINT);
   double tol = pip * 0.5;
   return (closePrice >= entry - tol && closePrice <= entry + tol);
  }

void HandlePositionClosed(const long posId, const datetime nowSrv)
  {
   double netPnl = 0.0;
   double closePrice = 0.0;
   double entryPrice = g_pos.entryPrice;
   datetime closeTime = nowSrv;
   ENUM_DEAL_REASON dealReason = DEAL_REASON_CLIENT;
   bool haveOut = false;

   if(HistorySelectByPosition(posId))
     {
      int total = HistoryDealsTotal();
      for(int i = 0; i < total; i++)
        {
         ulong dt = HistoryDealGetTicket(i);
         if(dt == 0) continue;
         double p = HistoryDealGetDouble(dt, DEAL_PROFIT) +
                    HistoryDealGetDouble(dt, DEAL_SWAP) +
                    HistoryDealGetDouble(dt, DEAL_COMMISSION) +
                    HistoryDealGetDouble(dt, DEAL_FEE);
         netPnl += p;
         long de = HistoryDealGetInteger(dt, DEAL_ENTRY);
         if(de == DEAL_ENTRY_OUT || de == DEAL_ENTRY_OUT_BY)
           {
            closePrice = HistoryDealGetDouble(dt, DEAL_PRICE);
            closeTime = (datetime)HistoryDealGetInteger(dt, DEAL_TIME);
            dealReason = (ENUM_DEAL_REASON)HistoryDealGetInteger(dt, DEAL_REASON);
            haveOut = true;
           }
         if(de == DEAL_ENTRY_IN)
            entryPrice = HistoryDealGetDouble(dt, DEAL_PRICE);
        }
     }

   if(!haveOut)
     {
      closePrice = (g_pos.dir > 0) ? BidPrice(g_pos.symbol) : AskPrice(g_pos.symbol);
      dealReason = DEAL_REASON_CLIENT;
     }

   string reason = "";
   bool isTpWin = false;
   bool isBe = false;
   if(g_pos.closeRequested && g_pos.closeReason != "")
     {
      reason = g_pos.closeReason;
     }
   else if(dealReason == DEAL_REASON_TP)
     {
      reason = "TP";
      isTpWin = true;
     }
   else if(dealReason == DEAL_REASON_SL)
     {
      if(g_pos.beMoved && IsBeClosePrice(g_pos.symbol, g_pos.dir, g_pos.entryPrice, closePrice))
        {
         reason = "BE";
         isBe = true;
        }
      else
         reason = "SL";
     }
   else if(dealReason == DEAL_REASON_SO)
      reason = "STOPOUT";
   else
      reason = (netPnl > 0.0) ? "CLOSE_PROFIT" : "CLOSE_OTHER";

   if(g_pos.closeRequested && g_pos.closeReason == "NEWS_NFP_PRE" && isTpWin)
     {
      // TP hit before forced pre-news close
      reason = "TP";
      isTpWin = true;
      isBe = false;
     }

   double risk = g_pos.riskAmount;
   if(risk <= 0.0)
      risk = RiskAmountFor(g_pos.symbol, g_pos.entryPrice, g_pos.initialSl, g_pos.lot);
   double rMult = (risk > 0.0) ? netPnl / risk : 0.0;
   double pip = PipSize(g_pos.symbol);

   // Update daily counters before writing the trade row (row includes new counters).
   RiskOnTradeClosed(netPnl, isTpWin, isBe, reason);

   TradeLogEvent("CLOSE", closeTime, g_pos.symbol, g_pos.dir, g_pos.positionId,
                 g_pos.orderTicket, g_pos.entryType, g_pos.lot, closePrice,
                 g_pos.sl, g_pos.tp, g_pos.entryPrice,
                 MathAbs(g_pos.entryPrice - g_pos.initialSl) / pip,
                 g_pos.plannedSlPips, risk, g_pos.riskPct, rMult, netPnl, reason,
                 g_pos.score, g_pos.newsState, g_pos.newsEvents,
                 "deal_reason=" + EnumToString(dealReason) +
                 (g_pos.closeDetail != "" ? ";" + g_pos.closeDetail : ""));

   // Re-entry (ENT-6): a stop-out re-anchors the OB window from the stop-out bar.
   if(reason == "SL" || reason == "BE" || reason == "STOPOUT")
     {
      int si = ExecFindSymbolIndex(g_pos.symbol);
      if(si >= 0)
        {
         g_states[si].lastStopoutTime = closeTime;
        }
     }

   PrintFormat("FVGExec: %s closed %s %s lot=%.2f pnl=%.2f R=%.2f reason=%s dayLosses=%d dayStopped=%s",
               g_pos.symbol, g_pos.entryType, DirName(g_pos.dir), g_pos.lot, netPnl, rMult,
               reason, g_day.losses, g_day.stopped ? g_day.stopReason : "no");

   g_pos.active = false;
   g_pos.positionId = 0;
   g_pos.closeRequested = false;
   g_pos.closeReason = "";
   g_pos.closeDetail = "";
  }

void BindNewPosition(const long ticket, const string sym, const int dir, const double vol,
                     const double price, const double sl, const double tp, const datetime openTime)
  {
   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;
   double equity = AccountInfoDouble(ACCOUNT_EQUITY);

   g_pos.active = true;
   g_pos.symbol = sym;
   g_pos.dir = dir;
   g_pos.positionId = ticket;
   g_pos.entryPrice = price;
   g_pos.lot = vol;
   g_pos.openServer = openTime;
   g_pos.beMoved = false;
   g_pos.closeRequested = false;
   g_pos.closeReason = "";
   g_pos.closeDetail = "";

   if(g_pending.active)
     {
      g_pos.initialSl = g_pending.sl;
      g_pos.sl = sl;
      g_pos.tp = tp;
      g_pos.riskDist = MathAbs(price - g_pending.sl);
      g_pos.riskAmount = RiskAmountFor(sym, price, g_pending.sl, vol);
      g_pos.riskPct = (equity > 0.0) ? g_pos.riskAmount / equity * 100.0 : 0.0;
      g_pos.plannedSlPips = g_pending.plannedSlPips;
      g_pos.entryType = "LIMIT";
      g_pos.orderTicket = g_pending.orderTicket;
      g_pos.score = g_pending.score;
      g_pos.newsState = g_pending.newsState;
      g_pos.newsEvents = g_pending.newsEvents;

      TradeLogEvent("OPEN", openTime, sym, dir, ticket, g_pending.orderTicket, "LIMIT",
                    vol, price, sl, tp, price, MathAbs(price - g_pending.sl) / pip,
                    g_pending.plannedSlPips, g_pos.riskAmount, g_pos.riskPct,
                    EMPTY_VALUE, EMPTY_VALUE, "", g_pending.score,
                    g_pending.newsState, g_pending.newsEvents,
                    "limit_filled;case=" + g_pending.reason);
      PrintFormat("FVGExec: LIMIT filled %s %s lot=%.2f entry=%.5f sl=%.5f tp=%.5f",
                  sym, DirName(dir), vol, price, sl, tp);
      g_pending.active = false;
      g_pending.orderTicket = 0;
      return;
     }

   // Adopted position (EA restart or external fill).
   g_pos.initialSl = sl;
   g_pos.sl = sl;
   g_pos.tp = tp;
   g_pos.riskDist = (sl > 0.0) ? MathAbs(price - sl) : 0.0;
   g_pos.riskAmount = (sl > 0.0) ? RiskAmountFor(sym, price, sl, vol) : 0.0;
   g_pos.riskPct = (equity > 0.0) ? g_pos.riskAmount / equity * 100.0 : 0.0;
   g_pos.plannedSlPips = 0.0;
   g_pos.entryType = "ADOPTED";
   g_pos.orderTicket = 0;
   g_pos.score = "";
   g_pos.newsState = "";
   g_pos.newsEvents = "";
   TradeLogEvent("OPEN", openTime, sym, dir, ticket, 0, "ADOPTED", vol, price, sl, tp,
                 price, (sl > 0.0) ? MathAbs(price - sl) / pip : EMPTY_VALUE,
                 EMPTY_VALUE, g_pos.riskAmount, g_pos.riskPct, EMPTY_VALUE, EMPTY_VALUE,
                 "", "", "", "", "adopted_existing");
   PrintFormat("FVGExec: adopted existing position %s %s ticket=%I64d lot=%.2f",
               sym, DirName(dir), ticket, vol);
  }

void ReconcileExecution(const datetime nowSrv)
  {
   // 1) Check our tracked position
   if(g_pos.active)
     {
      if(!PositionSelectByTicket((ulong)g_pos.positionId))
        {
         // Position gone -> resolve close
         HandlePositionClosed(g_pos.positionId, nowSrv);
        }
      else
        {
         g_pos.sl = PositionGetDouble(POSITION_SL);
         g_pos.tp = PositionGetDouble(POSITION_TP);
        }
     }

   // 2) If not tracking, look for an owned position (limit fill or restart)
   if(!g_pos.active)
     {
      long ticket = 0;
      string psym = "";
      int pdir = 0;
      double pvol = 0, pprice = 0, psl = 0, ptp = 0;
      datetime ptime = 0;
      if(FindMagicPosition(ticket, psym, pdir, pvol, pprice, psl, ptp, ptime))
         BindNewPosition(ticket, psym, pdir, pvol, pprice, psl, ptp, ptime);
     }

   // 3) Pending order state
   if(g_pending.active)
     {
      bool orderAlive = false;
      if(OrderSelect((ulong)g_pending.orderTicket))
        {
         long st = OrderGetInteger(ORDER_STATE);
         if(st == ORDER_STATE_PLACED || st == ORDER_STATE_PARTIAL || st == ORDER_STATE_STARTED)
            orderAlive = true;
        }
      if(!orderAlive && !g_pos.active)
        {
         // The order may have filled (and even closed) between ticks, e.g. in
         // OHLC tester mode. Reconstruct from deal history before giving up.
         bool handled = false;
         long posId = g_pending.orderTicket;
         if(HistorySelectByPosition(posId))
           {
            int tot = HistoryDealsTotal();
            bool hasIn = false, hasOut = false;
            double inPrice = 0.0;
            datetime inTime = 0, outTime = 0;
            for(int i = 0; i < tot; i++)
              {
               ulong dt = HistoryDealGetTicket(i);
               if(dt == 0) continue;
               long de = HistoryDealGetInteger(dt, DEAL_ENTRY);
               if(de == DEAL_ENTRY_IN)
                 {
                  hasIn = true;
                  inPrice = HistoryDealGetDouble(dt, DEAL_PRICE);
                  inTime = (datetime)HistoryDealGetInteger(dt, DEAL_TIME);
                 }
               else if(de == DEAL_ENTRY_OUT || de == DEAL_ENTRY_OUT_BY)
                 {
                  hasOut = true;
                  outTime = (datetime)HistoryDealGetInteger(dt, DEAL_TIME);
                 }
              }
            if(hasIn)
              {
               BindNewPosition(posId, g_pending.symbol, g_pending.dir, g_pending.lot,
                               inPrice, g_pending.sl, g_pending.tp, inTime);
               if(hasOut && g_pos.active && !PositionSelectByTicket((ulong)posId))
                  HandlePositionClosed(posId, outTime);
               handled = true;
              }
           }
         if(!handled)
           {
            TradeLogEvent("CANCEL_LIMIT", nowSrv, g_pending.symbol, g_pending.dir,
                          g_pending.orderTicket, g_pending.orderTicket, "LIMIT", g_pending.lot,
                          g_pending.limitPrice, g_pending.sl, g_pending.tp, EMPTY_VALUE,
                          EMPTY_VALUE, EMPTY_VALUE, g_pending.riskAmount, EMPTY_VALUE,
                          EMPTY_VALUE, EMPTY_VALUE, "ORDER_GONE", g_pending.score,
                          g_pending.newsState, g_pending.newsEvents, "external_or_expired");
            g_pending.active = false;
            g_pending.orderTicket = 0;
           }
        }
     }
  }

void RequestClosePosition(const datetime nowSrv, const string reason, const string detail)
  {
   if(!g_pos.active) return;
   g_pos.closeRequested = true;
   g_pos.closeReason = reason;
   if(detail != "") g_pos.closeDetail = detail;

   string sym = g_pos.symbol;
   double bid = BidPrice(sym), ask = AskPrice(sym);
   if(bid <= 0.0 || ask <= 0.0) return;

   MqlTradeRequest req;
   MqlTradeResult res;
   ZeroMemory(req);
   req.action = TRADE_ACTION_DEAL;
   req.symbol = sym;
   req.volume = g_pos.lot;
   req.position = (ulong)g_pos.positionId;
   req.type = (g_pos.dir > 0) ? ORDER_TYPE_SELL : ORDER_TYPE_BUY;
   req.price = (g_pos.dir > 0) ? bid : ask;
   req.deviation = (ulong)g_cfg.maxSlippagePoints;
   req.magic = (ulong)g_cfg.magic;
   req.comment = "FVG close " + reason;
   req.type_filling = MarketFilling(sym);
   if(!SendOrderWithRetry(req, res))
     {
      static uint lastErr = 0;
      if(res.retcode != lastErr)
        {
         PrintFormat("FVGExec: close request failed %s %s: %s", sym, reason, RetcodeText(res.retcode));
         lastErr = res.retcode;
        }
     }
  }

// ------------------------------------------------------------------
// Open position management: news flat close and BE at 2R.
// ------------------------------------------------------------------
void ManageOpenPosition(const datetime nowSrv, const datetime nowNy)
  {
   if(!g_pos.active) return;
   string sym = g_pos.symbol;

   // 1) Mandatory news closes (NFP/CPI T-30, FOMC flat before 14:00)
   string reason = "", detail = "";
   datetime openNy = ServerToNy(g_pos.openServer);
   if(NewsFlatRequired(sym, nowNy, openNy, reason, detail))
     {
      RequestClosePosition(nowSrv, reason, detail);
      return;
     }
   if(g_pos.closeRequested)
     {
      // Retry an earlier close request that did not complete.
      RequestClosePosition(nowSrv, g_pos.closeReason, g_pos.closeDetail);
      return;
     }

   // 2) Breakeven at beTriggerR (RULES §7.4); <= 0 disables BE for sweeps.
   if(g_pos.beMoved) return;
   if(g_cfg.beTriggerR <= 0.0) return;
   if(g_pos.riskDist <= 0.0) return;
   if(g_pos.tp <= 0.0) return;
   double pip = PipSize(sym);
   if(pip <= 0.0) pip = 0.0001;
   double bid = BidPrice(sym), ask = AskPrice(sym);
   if(bid <= 0.0 || ask <= 0.0) return;

   double trig = g_pos.entryPrice + g_pos.dir * g_cfg.beTriggerR * g_pos.riskDist;
   bool reached = (g_pos.dir > 0) ? (bid >= trig) : (ask <= trig);
   if(!reached) return;

   double newSl = NormalizePrice(sym, g_pos.entryPrice + g_pos.dir * g_cfg.beOffsetPips * pip);
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   double stopsDist = (double)SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL) * point;
   if(g_pos.dir > 0 && bid - newSl < stopsDist) return;
   if(g_pos.dir < 0 && newSl - ask < stopsDist) return;

   MqlTradeRequest req;
   MqlTradeResult res;
   ZeroMemory(req);
   req.action = TRADE_ACTION_SLTP;
   req.position = (ulong)g_pos.positionId;
   req.symbol = sym;
   req.sl = newSl;
   req.tp = g_pos.tp;
   req.magic = (ulong)g_cfg.magic;
   if(!SendOrderWithRetry(req, res))
     {
      static uint lastBeErr = 0;
      if(res.retcode != lastBeErr)
        {
         PrintFormat("FVGExec: BE modify failed %s: %s", sym, RetcodeText(res.retcode));
         lastBeErr = res.retcode;
        }
      return;
     }
   double oldSl = g_pos.sl;
   g_pos.sl = newSl;
   g_pos.beMoved = true;
   TradeLogEvent("BE", nowSrv, sym, g_pos.dir, g_pos.positionId, g_pos.orderTicket,
                 g_pos.entryType, g_pos.lot, newSl, newSl, g_pos.tp, g_pos.entryPrice,
                 MathAbs(g_pos.entryPrice - g_pos.initialSl) / pip, g_pos.plannedSlPips,
                 g_pos.riskAmount, g_pos.riskPct, EMPTY_VALUE, EMPTY_VALUE, "", g_pos.score,
                 g_pos.newsState, g_pos.newsEvents,
                 "old_sl=" + DoubleToString(oldSl, 5) + ";2R_reached");
   PrintFormat("FVGExec: BE moved %s %s sl=%.5f (was %.5f)", sym, DirName(g_pos.dir), newSl, oldSl);
  }

// ------------------------------------------------------------------
// Pending limit management: cancel on invalidation / window / news /
// daily limit / expiry.
// ------------------------------------------------------------------
void CancelPendingOrder(const datetime nowSrv, const string reason)
  {
   if(!g_pending.active) return;
   long ticket = g_pending.orderTicket;
   bool removed = false;
   if(OrderSelect((ulong)ticket))
     {
      MqlTradeRequest req;
      MqlTradeResult res;
      ZeroMemory(req);
      ZeroMemory(res);
      req.action = TRADE_ACTION_REMOVE;
      req.order = (ulong)ticket;
      req.symbol = g_pending.symbol;
      req.magic = (ulong)g_cfg.magic;
      if(OrderSend(req, res) && IsTradeSuccess(res.retcode))
         removed = true;
     }
   else
      removed = true; // no longer active

   TradeLogEvent("CANCEL_LIMIT", nowSrv, g_pending.symbol, g_pending.dir, ticket, ticket,
                 "LIMIT", g_pending.lot, g_pending.limitPrice, g_pending.sl, g_pending.tp,
                 EMPTY_VALUE, EMPTY_VALUE, EMPTY_VALUE, g_pending.riskAmount, EMPTY_VALUE,
                 EMPTY_VALUE, EMPTY_VALUE, reason, g_pending.score, g_pending.newsState,
                 g_pending.newsEvents, removed ? "canceled" : "cancel_failed");
   if(removed)
     {
      g_pending.active = false;
      g_pending.orderTicket = 0;
     }
  }

void ManagePending(const datetime nowSrv, const datetime nowNy)
  {
   if(!g_pending.active) return;
   string sym = g_pending.symbol;
   string reason = "";

   if(g_day.stopped)
      reason = "DAILY_" + g_day.stopReason;

   if(reason == "")
     {
      int si = ExecFindSymbolIndex(sym);
      if(si < 0)
         reason = "NO_SYMBOL";
      else
        {
         SymState st = g_states[si];
         if(!st.setupActive || st.setupTf != g_pending.setupTf ||
            st.setupFvgFormTime != g_pending.setupFormTime ||
            MathAbs(st.setupTop - g_pending.setupTop) > 1e-12 ||
            MathAbs(st.setupBottom - g_pending.setupBottom) > 1e-12)
            reason = "SETUP_INVALIDATED";
         else if(st.setupDolPrice > 0.0)
           {
            double bid = BidPrice(sym), ask = AskPrice(sym);
            double px = (g_pending.dir > 0) ? bid : ask;
            if(g_pending.dir > 0 && px >= st.setupDolPrice) reason = "DOL_REACHED";
            if(g_pending.dir < 0 && px <= st.setupDolPrice) reason = "DOL_REACHED";
           }
        }
     }

   if(reason == "")
     {
      string gateReason = "", gateDetail = "";
      if(!NewsEntryAllowed(sym, nowNy, g_day.dayWin, gateReason, gateDetail))
         reason = gateReason;
     }

   if(reason == "" && g_cfg.retraceExpiryBars > 0)
     {
      long elapsedBars = ((long)nowSrv - (long)g_pending.placedServer) / 300;
      if(elapsedBars >= g_cfg.retraceExpiryBars)
         reason = "RETRACE_EXPIRY";
     }

   if(reason != "")
      CancelPendingOrder(nowSrv, reason);
  }

// ------------------------------------------------------------------
// Called on every tick (and timer in live) before/after signal eval.
// ------------------------------------------------------------------
void ManageExecution()
  {
   datetime nowSrv = TimeTradeServer();
   datetime nowNy = ServerToNy(nowSrv);
   RiskEnsureDay(nowNy);
   NewsMaybeReload();

   ReconcileExecution(nowSrv);
   if(g_pos.active) ManageOpenPosition(nowSrv, nowNy);
   if(g_pending.active) ManagePending(nowSrv, nowNy);
   ReconcileExecution(nowSrv);   // resolve immediate closes/fills from this call
  }

#endif // FVG_EXECUTION_MQH
