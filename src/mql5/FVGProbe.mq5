//+------------------------------------------------------------------+
//|                                                      FVGProbe.mq5|
//|  FVG Engine - environment probe (no trading).                    |
//|  Writes MQL5/Files/fvg_probe.tsv with account, clock, calendar,  |
//|  symbol and history info for the configured instruments.         |
//|  Attach once to any chart; it writes, waits briefly for history  |
//|  sync, writes bar coverage for the FX pairs and removes itself.  |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.01"

input bool InpSelectSymbols = true;   // add target symbols to Market Watch
input bool InpRequestHistory = true;  // request recent bars on each timeframe
input int  InpHistoryDelaySeconds = 12; // wait for history sync before bar report

const string PROBE_FILE = "fvg_probe.tsv";

// FX profile (bars are requested only for these).
string g_fx[] = {"EURUSD", "GBPUSD", "USDCAD", "USDJPY", "USDCHF", "NZDUSD", "AUDUSD"};

// Second-profile names are checked for availability/specs only.
string g_other[] = {"US30", "US100", "US500", "US2000", "XAUUSD", "XAGUSD", "XPTUSD", "USOIL"};

ENUM_TIMEFRAMES g_tfs[] = {
   PERIOD_M1, PERIOD_M5, PERIOD_M15, PERIOD_M30,
   PERIOD_H1, PERIOD_H2, PERIOD_H3, PERIOD_H4,
   PERIOD_D1, PERIOD_W1, PERIOD_MN1
};

int g_h = INVALID_HANDLE;
bool g_barsWritten = false;

//+------------------------------------------------------------------+
int OnInit()
{
   g_h = FileOpen(PROBE_FILE, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(g_h == INVALID_HANDLE)
   {
      PrintFormat("FVGProbe: cannot open %s, error=%d", PROBE_FILE, GetLastError());
      return INIT_FAILED;
   }
   g_barsWritten = false;

   Row(g_h, "section", "symbol", "field", "value");
   WriteChart(g_h);
   WriteAccount(g_h);
   WriteClock(g_h);
   WriteCalendar(g_h);
   WriteSymbols(g_h);
   FileFlush(g_h);

   if(!InpRequestHistory)
   {
      FileClose(g_h);
      g_h = INVALID_HANDLE;
      ExpertRemove();
      return INIT_SUCCEEDED;
   }

   int delay = InpHistoryDelaySeconds;
   if(delay < 1)
      delay = 1;
   EventSetTimer(delay);
   PrintFormat("FVGProbe: initial report written; bar report in %d s", delay);
   return INIT_SUCCEEDED;
}

//+------------------------------------------------------------------+
void OnTick()
{
}

//+------------------------------------------------------------------+
void OnTimer()
{
   EventKillTimer();
   if(g_barsWritten || g_h == INVALID_HANDLE)
      return;

   WriteAllBars(g_h);
   FileFlush(g_h);
   FileClose(g_h);
   g_h = INVALID_HANDLE;
   g_barsWritten = true;
   PrintFormat("FVGProbe: bar report written to %s", PROBE_FILE);
   ExpertRemove();
}

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
   EventKillTimer();
   if(g_h != INVALID_HANDLE)
   {
      FileClose(g_h);
      g_h = INVALID_HANDLE;
   }
}

//+------------------------------------------------------------------+
string Clean(const string s)
{
   string r = s;
   StringReplace(r, "\t", " ");
   StringReplace(r, "\r", " ");
   StringReplace(r, "\n", " ");
   return r;
}

//+------------------------------------------------------------------+
void Row(int h, const string section, const string symbol,
         const string field, const string value)
{
   FileWriteString(h, Clean(section) + "\t" + Clean(symbol) + "\t" +
                       Clean(field) + "\t" + Clean(value) + "\n");
}

//+------------------------------------------------------------------+
void WriteChart(int h)
{
   Row(h, "chart", _Symbol, "period",
       EnumToString(_Period));
   Row(h, "chart", _Symbol, "bars",
       (string)Bars(_Symbol, _Period));
}

//+------------------------------------------------------------------+
void WriteAccount(int h)
{
   Row(h, "account", "-", "login",
       (string)AccountInfoInteger(ACCOUNT_LOGIN));
   Row(h, "account", "-", "server",
       AccountInfoString(ACCOUNT_SERVER));
   Row(h, "account", "-", "company",
       AccountInfoString(ACCOUNT_COMPANY));
   Row(h, "account", "-", "currency",
       AccountInfoString(ACCOUNT_CURRENCY));
   Row(h, "account", "-", "leverage",
       (string)AccountInfoInteger(ACCOUNT_LEVERAGE));
   Row(h, "account", "-", "balance",
       DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2));
   Row(h, "account", "-", "equity",
       DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2));
   Row(h, "account", "-", "trade_mode",
       EnumToString((ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE)));
   Row(h, "account", "-", "margin_mode",
       EnumToString((ENUM_ACCOUNT_MARGIN_MODE)AccountInfoInteger(ACCOUNT_MARGIN_MODE)));
   Row(h, "account", "-", "trade_allowed",
       (string)AccountInfoInteger(ACCOUNT_TRADE_ALLOWED));
   Row(h, "account", "-", "trade_expert",
       (string)AccountInfoInteger(ACCOUNT_TRADE_EXPERT));

   Row(h, "terminal", "-", "name",
       TerminalInfoString(TERMINAL_NAME));
   Row(h, "terminal", "-", "company",
       TerminalInfoString(TERMINAL_COMPANY));
   Row(h, "terminal", "-", "build",
       (string)TerminalInfoInteger(TERMINAL_BUILD));
   Row(h, "terminal", "-", "path",
       TerminalInfoString(TERMINAL_PATH));
   Row(h, "terminal", "-", "data_path",
       TerminalInfoString(TERMINAL_DATA_PATH));
   Row(h, "terminal", "-", "trade_allowed",
       (string)TerminalInfoInteger(TERMINAL_TRADE_ALLOWED));
}

//+------------------------------------------------------------------+
void WriteClock(int h)
{
   datetime srv = TimeTradeServer();
   datetime gmt = TimeGMT();
   Row(h, "clock", "-", "server_time",
       TimeToString(srv, TIME_DATE | TIME_SECONDS));
   Row(h, "clock", "-", "server_minus_gmt_min",
       (string)(((long)srv - (long)gmt) / 60));
   Row(h, "clock", "-", "gmt_time",
       TimeToString(gmt, TIME_DATE | TIME_SECONDS));
   Row(h, "clock", "-", "local_time",
       TimeToString(TimeLocal(), TIME_DATE | TIME_SECONDS));
}

//+------------------------------------------------------------------+
void WriteCalendar(int h)
{
   datetime now = TimeTradeServer();
   MqlCalendarValue vals[];
   ResetLastError();
   int n = CalendarValueHistory(vals, now - 24 * 3600, now + 72 * 3600);
   int err = GetLastError();
   Row(h, "calendar", "-", "values_past24_next72",
       (string)n + " (err=" + (string)err + ")");
   if(n <= 0)
      return;

   int high = 0;
   int shown = 0;
   for(int i = 0; i < n; i++)
   {
      MqlCalendarEvent ev;
      if(!CalendarEventById(vals[i].event_id, ev))
         continue;
      if(ev.importance != CALENDAR_IMPORTANCE_HIGH)
         continue;
      high++;
      if(vals[i].time < now || shown >= 15)
         continue;

      MqlCalendarCountry country;
      string cur = "?";
      if(CalendarCountryById(ev.country_id, country))
         cur = country.currency;
      Row(h, "calendar_event", cur,
          TimeToString(vals[i].time, TIME_DATE | TIME_MINUTES), ev.name);
      shown++;
   }
   Row(h, "calendar", "-", "high_importance_count", (string)high);
}

//+------------------------------------------------------------------+
string FindVariants(const string base)
{
   string out = "";
   int total = SymbolsTotal(false);
   int count = 0;
   for(int i = 0; i < total && count < 12; i++)
   {
      string nm = SymbolName(i, false);
      if(StringFind(nm, base) >= 0)
      {
         if(out != "")
            out += ",";
         out += nm;
         count++;
      }
   }
   return out;
}

//+------------------------------------------------------------------+
bool IsFxSymbol(const string sym)
{
   for(int i = 0; i < ArraySize(g_fx); i++)
      if(g_fx[i] == sym)
         return true;
   return false;
}

//+------------------------------------------------------------------+
void SymRow(int h, const string sym, const string field, const string value)
{
   Row(h, "symbol", sym, field, value);
}

//+------------------------------------------------------------------+
void WriteSymbolSpec(int h, const string sym)
{
   SymRow(h, sym, "description", SymbolInfoString(sym, SYMBOL_DESCRIPTION));
   SymRow(h, sym, "path", SymbolInfoString(sym, SYMBOL_PATH));
   SymRow(h, sym, "digits", (string)SymbolInfoInteger(sym, SYMBOL_DIGITS));
   SymRow(h, sym, "point",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_POINT), 10));
   SymRow(h, sym, "spread_points",
          (string)SymbolInfoInteger(sym, SYMBOL_SPREAD));
   SymRow(h, sym, "spread_float",
          (string)SymbolInfoInteger(sym, SYMBOL_SPREAD_FLOAT));
   SymRow(h, sym, "contract_size",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_TRADE_CONTRACT_SIZE), 2));
   SymRow(h, sym, "tick_size",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE), 10));
   SymRow(h, sym, "tick_value",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE), 10));
   SymRow(h, sym, "tick_value_profit",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE_PROFIT), 10));
   SymRow(h, sym, "volume_min",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN), 4));
   SymRow(h, sym, "volume_max",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX), 4));
   SymRow(h, sym, "volume_step",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP), 4));
   SymRow(h, sym, "stops_level",
          (string)SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL));
   SymRow(h, sym, "freeze_level",
          (string)SymbolInfoInteger(sym, SYMBOL_TRADE_FREEZE_LEVEL));
   SymRow(h, sym, "trade_mode",
          EnumToString((ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(sym, SYMBOL_TRADE_MODE)));
   SymRow(h, sym, "calc_mode",
          EnumToString((ENUM_SYMBOL_CALC_MODE)SymbolInfoInteger(sym, SYMBOL_TRADE_CALC_MODE)));
   SymRow(h, sym, "currency_base", SymbolInfoString(sym, SYMBOL_CURRENCY_BASE));
   SymRow(h, sym, "currency_profit", SymbolInfoString(sym, SYMBOL_CURRENCY_PROFIT));
   SymRow(h, sym, "currency_margin", SymbolInfoString(sym, SYMBOL_CURRENCY_MARGIN));
   SymRow(h, sym, "swap_long",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_SWAP_LONG), 4));
   SymRow(h, sym, "swap_short",
          DoubleToString(SymbolInfoDouble(sym, SYMBOL_SWAP_SHORT), 4));

   MqlTick tick;
   if(SymbolInfoTick(sym, tick))
   {
      double pt = SymbolInfoDouble(sym, SYMBOL_POINT);
      SymRow(h, sym, "tick_bid", DoubleToString(tick.bid, 10));
      SymRow(h, sym, "tick_ask", DoubleToString(tick.ask, 10));
      if(pt > 0 && tick.bid > 0 && tick.ask > 0)
         SymRow(h, sym, "spread_calc_points",
                DoubleToString((tick.ask - tick.bid) / pt, 2));
      SymRow(h, sym, "tick_time",
             TimeToString(tick.time, TIME_DATE | TIME_SECONDS));
   }
}

//+------------------------------------------------------------------+
void WriteSymbolBars(int h, const string sym)
{
   MqlRates rates[];
   for(int i = 0; i < ArraySize(g_tfs); i++)
   {
      ENUM_TIMEFRAMES tf = g_tfs[i];
      ArraySetAsSeries(rates, true);
      int copied = CopyRates(sym, tf, 0, 10, rates);
      int copiedErr = GetLastError();
      int bars = Bars(sym, tf);
      string val = "bars=" + (string)bars + " copied=" + (string)copied;
      if(copied < 0)
         val += " err=" + (string)copiedErr;
      if(bars > 0)
      {
         datetime first = iTime(sym, tf, bars - 1);
         datetime last = iTime(sym, tf, 0);
         if(first > 0)
            val += " first=" + TimeToString(first, TIME_DATE | TIME_MINUTES);
         if(last > 0)
            val += " last=" + TimeToString(last, TIME_DATE | TIME_MINUTES);
      }
      Row(h, "bars", sym, EnumToString(tf), val);
   }
}

//+------------------------------------------------------------------+
void WriteAllBars(int h)
{
   for(int i = 0; i < ArraySize(g_fx); i++)
   {
      string sym = g_fx[i];
      if(SymbolInfoDouble(sym, SYMBOL_POINT) <= 0)
         continue;
      WriteSymbolBars(h, sym);
   }
}

//+------------------------------------------------------------------+
void CheckSymbol(int h, const string sym)
{
   ResetLastError();
   bool selected = InpSelectSymbols ? SymbolSelect(sym, true) : false;
   int selErr = GetLastError();
   bool exists = false;

   if(selected)
      exists = true;
   else
   {
      double pt = SymbolInfoDouble(sym, SYMBOL_POINT);
      exists = (pt > 0);
   }

   Row(h, "symbol_lookup", sym, "exists",
       (string)exists + " selected=" + (string)selected +
       " err=" + (string)selErr);
   if(!exists)
   {
      Row(h, "symbol_lookup", sym, "variants", FindVariants(sym));
      return;
   }
   WriteSymbolSpec(h, sym);
}

//+------------------------------------------------------------------+
void WriteSymbols(int h)
{
   for(int i = 0; i < ArraySize(g_fx); i++)
      CheckSymbol(h, g_fx[i]);
   for(int i = 0; i < ArraySize(g_other); i++)
      CheckSymbol(h, g_other[i]);
}
//+------------------------------------------------------------------+
