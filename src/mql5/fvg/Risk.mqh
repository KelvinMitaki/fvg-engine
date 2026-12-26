//+------------------------------------------------------------------+
//|  FVG Engine — daily limits, counters and position sizing         |
//|  (RULES §7.1, §7.5; reset 00:00 NY; account-wide).               |
//+------------------------------------------------------------------+
#ifndef FVG_RISK_MQH
#define FVG_RISK_MQH

#include "Types.mqh"
#include "Utils.mqh"
#include "NyTime.mqh"
#include "Config.mqh"

struct DayState
  {
   int      dayKey;
   datetime dayStartNy;
   double   startEquity;
   int      losses;
   int      wins;
   int      tradesClosed;
   double   realizedPnl;
   bool     dayWin;
   bool     stopped;
   string   stopReason;
  };

DayState g_day;

// Run-level counters for the sweep summary (reset once per EA init).
int g_statDaysStopped = 0;
int g_statDaysWon = 0;

void RiskResetDay(const datetime nowNy, const double equity)
  {
   g_day.dayKey = NyDayKey(nowNy);
   g_day.dayStartNy = NyDayStart(nowNy);
   g_day.startEquity = equity;
   g_day.losses = 0;
   g_day.wins = 0;
   g_day.tradesClosed = 0;
   g_day.realizedPnl = 0.0;
   g_day.dayWin = false;
   g_day.stopped = false;
   g_day.stopReason = "";
  }

// Restart recovery: rebuild today's realized PnL / loss / TP-win counters
// from terminal deal history (magic-filtered, NY-day bucketed).
void RiskRebuildFromHistory(const datetime nowNy, const double equity)
  {
   datetime nowSrv = TimeTradeServer();
   if(!HistorySelect((datetime)((long)nowSrv - 2 * 86400), (datetime)((long)nowSrv + 3600)))
      return;
   int total = HistoryDealsTotal();
   long posIds[];
   double nets[];
   bool tpFlags[];
   int n = 0;

   for(int i = 0; i < total; i++)
     {
      ulong ticket = HistoryDealGetTicket(i);
      if(ticket == 0) continue;
      if(HistoryDealGetInteger(ticket, DEAL_MAGIC) != g_cfg.magic) continue;
      long entry = HistoryDealGetInteger(ticket, DEAL_ENTRY);
      if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_OUT_BY) continue;
      datetime tNy = ServerToNy((datetime)HistoryDealGetInteger(ticket, DEAL_TIME));
      if(NyDayKey(tNy) != g_day.dayKey) continue;
      long pid = HistoryDealGetInteger(ticket, DEAL_POSITION_ID);
      double net = HistoryDealGetDouble(ticket, DEAL_PROFIT) +
                   HistoryDealGetDouble(ticket, DEAL_SWAP) +
                   HistoryDealGetDouble(ticket, DEAL_COMMISSION) +
                   HistoryDealGetDouble(ticket, DEAL_FEE);
      bool isTp = (HistoryDealGetInteger(ticket, DEAL_REASON) == DEAL_REASON_TP);
      int found = -1;
      for(int k = 0; k < n; k++)
         if(posIds[k] == pid) { found = k; break; }
      if(found < 0)
        {
         ArrayResize(posIds, n + 1);
         ArrayResize(nets, n + 1);
         ArrayResize(tpFlags, n + 1);
         posIds[n] = pid;
         nets[n] = net;
         tpFlags[n] = isTp;
         n++;
        }
      else
        {
         nets[found] += net;
         if(isTp) tpFlags[found] = true;
        }
     }

   for(int k = 0; k < n; k++)
     {
      double net = nets[k];
      bool isTp = tpFlags[k];
      if(isTp)
        {
         g_day.wins++;
         g_day.dayWin = true;
         g_day.tradesClosed++;
         g_day.realizedPnl += net;
        }
      else if(MathAbs(net) < 0.0000001)
        {
         // breakeven: excluded from counters
        }
      else
        {
         g_day.tradesClosed++;
         g_day.realizedPnl += net;
         if(net < 0.0) g_day.losses++;
        }
     }
   if(g_day.dayWin && g_cfg.winStopsDay)
     {
      g_day.stopped = true;
      g_day.stopReason = "DAY_WON";
     }
   if(!g_day.stopped && g_day.losses >= g_cfg.maxLossesDay)
     {
      g_day.stopped = true;
      g_day.stopReason = "MAX_LOSSES";
     }
   if(!g_day.stopped && g_day.startEquity > 0.0 &&
      (-g_day.realizedPnl / g_day.startEquity * 100.0) >= g_cfg.maxDailyLossPct - 1e-9)
     {
      g_day.stopped = true;
      g_day.stopReason = "LOSS_CAP";
     }
   if(n > 0)
      PrintFormat("FVGRisk: rebuilt day %d from history: closes=%d losses=%d wins=%d pnl=%.2f stopped=%s",
                  g_day.dayKey, g_day.tradesClosed, g_day.losses, g_day.wins,
                  g_day.realizedPnl, g_day.stopped ? g_day.stopReason : "no");
  }

void RiskInit(const datetime nowNy)
  {
   g_statDaysStopped = 0;
   g_statDaysWon = 0;
   g_day.dayKey = 0;
   RiskResetDay(nowNy, AccountInfoDouble(ACCOUNT_EQUITY));
   RiskRebuildFromHistory(nowNy, g_day.startEquity);
  }

// Call on every tick; resets counters when the NY calendar day changes.
void RiskEnsureDay(const datetime nowNy)
  {
   int dk = NyDayKey(nowNy);
   if(dk == g_day.dayKey) return;
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   RiskResetDay(nowNy, eq);
   PrintFormat("FVGRisk: new NY day %d startEquity=%.2f", dk, eq);
  }

bool RiskDayStopped(string &reason)
  {
   reason = g_day.stopReason;
   return g_day.stopped;
  }

void RiskCheckStopAfterUpdate(const string context)
  {
   if(g_day.stopped) return;
   if(g_day.dayWin && g_cfg.winStopsDay)
     {
      g_day.stopped = true;
      g_day.stopReason = "DAY_WON";
     }
   else if(g_day.losses >= g_cfg.maxLossesDay)
     {
      g_day.stopped = true;
      g_day.stopReason = "MAX_LOSSES";
     }
   else if(g_day.startEquity > 0.0 &&
           (-g_day.realizedPnl / g_day.startEquity * 100.0) >= g_cfg.maxDailyLossPct - 1e-9)
     {
      g_day.stopped = true;
      g_day.stopReason = "LOSS_CAP";
     }
   if(g_day.stopped)
     {
      g_statDaysStopped++;
      if(g_day.stopReason == "DAY_WON") g_statDaysWon++;
      PrintFormat("FVGRisk: STOP day %d (%s) after %s: losses=%d pnl=%.2f (%.2f%%)",
                  g_day.dayKey, g_day.stopReason, context, g_day.losses, g_day.realizedPnl,
                  g_day.startEquity > 0 ? g_day.realizedPnl / g_day.startEquity * 100.0 : 0.0);
     }
  }

// Update daily counters for a closed trade.
void RiskOnTradeClosed(const double netPnl, const bool isTpWin, const bool isBe,
                       const string closeReason)
  {
   if(isBe)
     {
      // Breakevens do not count (RULES §7.5)
      return;
     }
   g_day.tradesClosed++;
   g_day.realizedPnl += netPnl;
   if(isTpWin)
     {
      g_day.wins++;
      g_day.dayWin = true;
     }
   else if(netPnl < 0.0)
     {
      g_day.losses++;
     }
   RiskCheckStopAfterUpdate(closeReason);
  }

// Money risk of a given lot size for an entry/SL pair (account currency).
double RiskAmountFor(const string sym, const double entryPrice, const double slPrice,
                     const double lot)
  {
   double slDist = MathAbs(entryPrice - slPrice);
   double tickSize = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE);
   if(tickSize <= 0.0) tickSize = SymbolInfoDouble(sym, SYMBOL_POINT);
   if(tickValue <= 0.0) tickValue = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE_PROFIT);
   if(tickSize <= 0.0 || tickValue <= 0.0) return 0.0;
   return slDist / tickSize * tickValue * lot;
  }

double RiskCalcLots(const string sym, const double entryPrice, const double slPrice,
                    const bool isLong, double &riskAmount, string &reason)
  {
   reason = "";
   riskAmount = 0.0;
   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   double targetRisk = equity * g_cfg.riskPerTradePct / 100.0;
   if(targetRisk <= 0.0)
     {
      reason = "INVALID_RISK_PCT";
      return 0.0;
     }
   double slDist = MathAbs(entryPrice - slPrice);
   if(slDist <= 0.0)
     {
      reason = "ZERO_SL_DIST";
      return 0.0;
     }
   double tickSize = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE);
   if(tickSize <= 0.0) tickSize = SymbolInfoDouble(sym, SYMBOL_POINT);
   if(tickValue <= 0.0) tickValue = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE_PROFIT);
   if(tickSize <= 0.0 || tickValue <= 0.0)
     {
      reason = "NO_TICK_VALUE";
      return 0.0;
     }
   double riskPerLot = slDist / tickSize * tickValue;
   if(riskPerLot <= 0.0)
     {
      reason = "NO_RISK_PER_LOT";
      return 0.0;
     }

   double minLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   if(step <= 0.0) step = minLot;
   if(minLot <= 0.0) minLot = step;

   double raw = targetRisk / riskPerLot;
   double lots = MathFloor(raw / step + 1e-9) * step;
   int lotDigits = 0;
   double tmpStep = step;
   while(tmpStep < 0.999999 && lotDigits < 8)
     {
      tmpStep *= 10.0;
      lotDigits++;
     }
   lots = NormalizeDouble(lots, lotDigits);
   if(lots < minLot - 1e-12)
     {
      reason = "LOT_BELOW_MIN";
      return 0.0;
     }
   if(lots > maxLot) lots = maxLot;

   // Margin sanity: reduce size stepwise if free margin is insufficient.
   ENUM_ORDER_TYPE ot = isLong ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double freeMargin = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   double margin = 0.0;
   int guard = 0;
   while(lots >= minLot - 1e-12 && guard++ < 1000)
     {
      if(!OrderCalcMargin(ot, sym, lots, entryPrice, margin))
        {
         reason = "MARGIN_CALC_FAILED";
         return 0.0;
        }
      if(margin <= freeMargin * 0.80) break;
      lots = NormalizeDouble(lots - step, lotDigits);
     }
   if(lots < minLot - 1e-12)
     {
      reason = "NO_MARGIN";
      return 0.0;
     }
   if(margin > freeMargin * 0.80)
     {
      reason = "NO_MARGIN";
      return 0.0;
     }

   riskAmount = riskPerLot * lots;
   return lots;
  }

#endif // FVG_RISK_MQH
