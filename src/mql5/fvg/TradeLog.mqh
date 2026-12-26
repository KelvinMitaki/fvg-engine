//+------------------------------------------------------------------+
//|  FVG Engine — append-only trade/order lifecycle CSV (RULES §11)  |
//+------------------------------------------------------------------+
#ifndef FVG_TRADELOG_MQH
#define FVG_TRADELOG_MQH

#include "Utils.mqh"
#include "NyTime.mqh"
#include "Config.mqh"
#include "Risk.mqh"
#include "Log.mqh"

int g_tradeLogHandle = INVALID_HANDLE;

struct TradeLogRecord
  {
   datetime tsServer;
   string   eventName;
   string   symbol;
   string   direction;
   long     ticket;
   long     orderTicket;
   string   entryType;
   double   lot;
   double   price;
   double   sl;
   double   tp;
   double   entryPrice;
   double   slPips;
   double   plannedSlPips;
   double   riskAmount;
   double   riskPct;
   double   rMultiple;
   double   pnl;
   string   exitReason;
   string   score;
   string   newsState;
   string   newsEvents;
   string   notes;
  };

void InitTradeLogRecord(TradeLogRecord &r)
  {
   r.tsServer = 0;
   r.eventName = "";
   r.symbol = "";
   r.direction = "";
   r.ticket = 0;
   r.orderTicket = 0;
   r.entryType = "";
   r.lot = EMPTY_VALUE;
   r.price = EMPTY_VALUE;
   r.sl = EMPTY_VALUE;
   r.tp = EMPTY_VALUE;
   r.entryPrice = EMPTY_VALUE;
   r.slPips = EMPTY_VALUE;
   r.plannedSlPips = EMPTY_VALUE;
   r.riskAmount = EMPTY_VALUE;
   r.riskPct = EMPTY_VALUE;
   r.rMultiple = EMPTY_VALUE;
   r.pnl = EMPTY_VALUE;
   r.exitReason = "";
   r.score = "";
   r.newsState = "";
   r.newsEvents = "";
   r.notes = "";
  }

string TNum(const double v, const int digits = 5)
  {
   if(v == EMPTY_VALUE || !MathIsValidNumber(v)) return "";
   return DoubleToString(v, digits);
  }

bool TradeLogOpen(const string file, const bool append = true)
  {
   bool fresh = false;
   if(append)
     {
      g_tradeLogHandle = FileOpen(file, FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(g_tradeLogHandle == INVALID_HANDLE)
        {
         g_tradeLogHandle = FileOpen(file, FILE_WRITE | FILE_TXT | FILE_ANSI);
         fresh = true;
        }
     }
   else
     {
      g_tradeLogHandle = FileOpen(file, FILE_WRITE | FILE_TXT | FILE_ANSI);
      fresh = true;
     }
   if(g_tradeLogHandle == INVALID_HANDLE)
      return false;
   if(!fresh && FileSize(g_tradeLogHandle) == 0)
      fresh = true;
   if(fresh)
     {
      string hdr =
         "event,ts_ny,ts_utc,ts_server,symbol,direction,ticket,order_ticket,"
         "entry_type,lot,price,sl,tp,entry_price,sl_pips,planned_sl_pips,"
         "risk_amount,risk_pct,r_multiple,pnl,exit_reason,score,news_state,news_events,"
         "daily_losses,daily_pnl_pct,day_win,day_stopped,notes,rule_version\n";
      FileWriteString(g_tradeLogHandle, hdr);
     }
   else
      FileSeek(g_tradeLogHandle, 0, SEEK_END);
   return true;
  }

void TradeLogClose()
  {
   if(g_tradeLogHandle != INVALID_HANDLE)
     {
      FileFlush(g_tradeLogHandle);
      FileClose(g_tradeLogHandle);
      g_tradeLogHandle = INVALID_HANDLE;
     }
  }

void TradeLogWrite(TradeLogRecord &r)
  {
   if(g_tradeLogHandle == INVALID_HANDLE) return;
   datetime utc = ServerToUtc(r.tsServer);
   datetime ny = UtcToNy(utc);
   string line = "";
   line += CsvField(r.eventName) + ",";
   line += CsvField(NyTimeStr(ny)) + ",";
   line += CsvField(TimeToString(utc, TIME_DATE | TIME_SECONDS)) + ",";
   line += CsvField(TimeToString(r.tsServer, TIME_DATE | TIME_SECONDS)) + ",";
   line += CsvField(r.symbol) + ",";
   line += CsvField(r.direction) + ",";
   line += CsvField((string)r.ticket) + ",";
   line += CsvField((string)r.orderTicket) + ",";
   line += CsvField(r.entryType) + ",";
   line += CsvField(TNum(r.lot, 2)) + ",";
   int pd = 5;
   if(StringLen(r.symbol) > 0) pd = PriceDigits(r.symbol);
   line += CsvField(TNum(r.price, pd)) + ",";
   line += CsvField(TNum(r.sl, pd)) + ",";
   line += CsvField(TNum(r.tp, pd)) + ",";
   line += CsvField(TNum(r.entryPrice, pd)) + ",";
   line += CsvField(TNum(r.slPips, 2)) + ",";
   line += CsvField(TNum(r.plannedSlPips, 2)) + ",";
   line += CsvField(TNum(r.riskAmount, 2)) + ",";
   line += CsvField(TNum(r.riskPct, 4)) + ",";
   line += CsvField(TNum(r.rMultiple, 3)) + ",";
   line += CsvField(TNum(r.pnl, 2)) + ",";
   line += CsvField(r.exitReason) + ",";
   line += CsvField(r.score) + ",";
   line += CsvField(r.newsState) + ",";
   line += CsvField(r.newsEvents) + ",";
   line += CsvField(IntegerToString(g_day.losses)) + ",";
   line += CsvField(g_day.startEquity > 0 ? DoubleToString(g_day.realizedPnl / g_day.startEquity * 100.0, 3) : "0") + ",";
   line += CsvField(g_day.dayWin) + ",";
   line += CsvField(g_day.stopped) + ",";
   line += CsvField(r.notes) + ",";
   line += CsvField(FVG_RULE_VERSION) + "\n";
   FileWriteString(g_tradeLogHandle, line);
   FileFlush(g_tradeLogHandle);
  }

#endif // FVG_TRADELOG_MQH
