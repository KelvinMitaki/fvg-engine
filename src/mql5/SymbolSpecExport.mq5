//+------------------------------------------------------------------+
//| SymbolSpecExport.mq5 — read-only broker symbol/spec probe        |
//| Selects matching symbols in Market Watch and writes exact specs  |
//| to MQL5/Files/symbol_spec_export.csv. No trading.                |
//+------------------------------------------------------------------+
#property copyright "FVG Engine"
#property version   "1.00"
#property script_show_inputs

input string InpOutFile = "symbol_spec_export.csv";

string g_logical[15] = {
   "EURUSD", "GBPUSD", "USDJPY", "USDCAD", "USDCHF", "AUDUSD", "NZDUSD",
   "US30", "US100", "US500", "US2000", "USOIL", "GOLD", "SILVER", "PLATINUM"
};
string g_aliases[15] = {
   "EURUSD", "GBPUSD", "USDJPY", "USDCAD", "USDCHF", "AUDUSD", "NZDUSD",
   "US30,DOW,DJI", "US100,USTEC,NAS100,NDX100,TECH",
   "US500,SPX500,SP500", "US2000,RUT2000,RUSSELL",
   "USOIL,WTI,XTI,XTIUSD,CRUDE",
   "GOLD,XAU,XAUUSD", "SILVER,XAG,XAGUSD", "PLATINUM,XPT,XPTUSD"
};

string Clean(string s)
{
   StringReplace(s, ",", ";");
   StringReplace(s, "\r", " ");
   StringReplace(s, "\n", " ");
   return s;
}

string Quote(string s)
{
   StringReplace(s, "\"", "'");
   return "\"" + s + "\"";
}

bool MatchesAlias(const string sym_upper, const string alias_list)
{
   string aliases[];
   int n = StringSplit(alias_list, ',', aliases);
   for(int k = 0; k < n; k++)
   {
      string a = aliases[k];
      StringTrimLeft(a); StringTrimRight(a);
      StringToUpper(a);
      if(a == "") continue;
      int pos = StringFind(sym_upper, a);
      if(pos < 0) continue;
      // Base token match: exact or followed by non-letter separator/suffix;
      // allow leading broker prefix (e.g. m.EURUSD) too.
      if(pos == 0)
      {
         int end = StringLen(a);
         if(StringLen(sym_upper) == end) return true;
         ushort ch = StringGetCharacter(sym_upper, end);
         if(!((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z'))) return true;
         // Common broker suffixes directly appended: m, .m, _, pro, ecn, raw, c, z
         string tail = StringSubstr(sym_upper, end);
         if(tail == "M" || tail == "PRO" || tail == "RAW" || tail == "ECN" ||
            tail == "C" || tail == "Z" || tail == "MICRO" || tail == "MINI")
            return true;
      }
      else
      {
         // allow prefix like "m." / "FX_" before alias, require token boundary after
         int end = pos + StringLen(a);
         if(StringLen(sym_upper) == end) return true;
         ushort ch = StringGetCharacter(sym_upper, end);
         if(!((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z'))) return true;
      }
   }
   return false;
}

void WriteSpec(int h, const string logical, const string sym)
{
   SymbolSelect(sym, true);
   double bid = SymbolInfoDouble(sym, SYMBOL_BID);
   double ask = SymbolInfoDouble(sym, SYMBOL_ASK);
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   double tick_size = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   double tick_value = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE);
   double tick_value_profit = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE_PROFIT);
   double contract = SymbolInfoDouble(sym, SYMBOL_TRADE_CONTRACT_SIZE);
   double vol_min = SymbolInfoDouble(sym, SYMBOL_VOLUME_MIN);
   double vol_max = SymbolInfoDouble(sym, SYMBOL_VOLUME_MAX);
   double vol_step = SymbolInfoDouble(sym, SYMBOL_VOLUME_STEP);
   long spread = SymbolInfoInteger(sym, SYMBOL_SPREAD);
   long digits = SymbolInfoInteger(sym, SYMBOL_DIGITS);
   long stops = SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL);
   long freeze = SymbolInfoInteger(sym, SYMBOL_TRADE_FREEZE_LEVEL);
   long spread_float = SymbolInfoInteger(sym, SYMBOL_SPREAD_FLOAT);
   long trade_mode = SymbolInfoInteger(sym, SYMBOL_TRADE_MODE);
   long calc_mode = SymbolInfoInteger(sym, SYMBOL_TRADE_CALC_MODE);
   long expiration = SymbolInfoInteger(sym, SYMBOL_EXPIRATION_MODE);
   long filling = SymbolInfoInteger(sym, SYMBOL_FILLING_MODE);
   double swap_long = SymbolInfoDouble(sym, SYMBOL_SWAP_LONG);
   double swap_short = SymbolInfoDouble(sym, SYMBOL_SWAP_SHORT);
   long swap_mode = SymbolInfoInteger(sym, SYMBOL_SWAP_MODE);
   double margin_init = SymbolInfoDouble(sym, SYMBOL_MARGIN_INITIAL);
   double session_buy = 0, session_sell = 0;
   MqlTick tick;
   bool has_tick = SymbolInfoTick(sym, tick);
   double live_spread_price = (ask > 0 && bid > 0) ? (ask - bid) : 0.0;
   double spread_points = (point > 0) ? live_spread_price / point : 0.0;

   string row = "";
   row += Quote(logical) + ",";
   row += Quote(sym) + ",";
   row += Quote(SymbolInfoString(sym, SYMBOL_DESCRIPTION)) + ",";
   row += Quote(SymbolInfoString(sym, SYMBOL_PATH)) + ",";
   row += IntegerToString(digits) + ",";
   row += DoubleToString(point, 10) + ",";
   row += DoubleToString(tick_size, 10) + ",";
   row += DoubleToString(tick_value, 10) + ",";
   row += DoubleToString(tick_value_profit, 10) + ",";
   row += DoubleToString(contract, 4) + ",";
   row += IntegerToString(spread) + ",";
   row += DoubleToString(spread_points, 4) + ",";
   row += DoubleToString(live_spread_price, 10) + ",";
   row += DoubleToString(bid, 10) + ",";
   row += DoubleToString(ask, 10) + ",";
   row += IntegerToString(stops) + ",";
   row += IntegerToString(freeze) + ",";
   row += IntegerToString(spread_float) + ",";
   row += IntegerToString(trade_mode) + ",";
   row += IntegerToString(calc_mode) + ",";
   row += IntegerToString(expiration) + ",";
   row += IntegerToString(filling) + ",";
   row += DoubleToString(vol_min, 4) + ",";
   row += DoubleToString(vol_max, 4) + ",";
   row += DoubleToString(vol_step, 4) + ",";
   row += DoubleToString(swap_long, 6) + ",";
   row += DoubleToString(swap_short, 6) + ",";
   row += IntegerToString(swap_mode) + ",";
   row += DoubleToString(margin_init, 6) + ",";
   row += Quote(SymbolInfoString(sym, SYMBOL_CURRENCY_BASE)) + ",";
   row += Quote(SymbolInfoString(sym, SYMBOL_CURRENCY_PROFIT)) + ",";
   row += Quote(SymbolInfoString(sym, SYMBOL_CURRENCY_MARGIN)) + ",";
   row += (has_tick ? TimeToString(tick.time, TIME_DATE | TIME_SECONDS) : "");
   FileWriteString(h, row + "\n");
}

void OnStart()
{
   int h = FileOpen(InpOutFile, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
   {
      PrintFormat("SymbolSpecExport: cannot open %s err=%d", InpOutFile, GetLastError());
      return;
   }
   FileWriteString(h, "logical,symbol,description,path,digits,point,tick_size,tick_value,tick_value_profit,contract_size,spread_points_integer,spread_points_float,live_spread_price,bid,ask,stops_level,freeze_level,spread_float,trade_mode,calc_mode,expiration_mode,filling_mode,volume_min,volume_max,volume_step,swap_long,swap_short,swap_mode,margin_initial,currency_base,currency_profit,currency_margin,tick_time\n");

   // account/server metadata as comment rows? Use separate meta file
   int mh = FileOpen("symbol_spec_export_meta.csv", FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(mh != INVALID_HANDLE)
   {
      FileWriteString(mh, "account,company,server,currency,leverage,balance,equity,trade_mode,margin_mode,terminal_name,terminal_company,build,data_path,server_minus_gmt_min,symbols_total\n");
      datetime srv = TimeTradeServer();
      datetime gmt = TimeGMT();
      FileWriteString(mh,
         IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "," +
         Quote(AccountInfoString(ACCOUNT_COMPANY)) + "," +
         Quote(AccountInfoString(ACCOUNT_SERVER)) + "," +
         Quote(AccountInfoString(ACCOUNT_CURRENCY)) + "," +
         IntegerToString(AccountInfoInteger(ACCOUNT_LEVERAGE)) + "," +
         DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + "," +
         DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2) + "," +
         IntegerToString(AccountInfoInteger(ACCOUNT_TRADE_MODE)) + "," +
         IntegerToString(AccountInfoInteger(ACCOUNT_MARGIN_MODE)) + "," +
         Quote(TerminalInfoString(TERMINAL_NAME)) + "," +
         Quote(TerminalInfoString(TERMINAL_COMPANY)) + "," +
         IntegerToString(TerminalInfoInteger(TERMINAL_BUILD)) + "," +
         Quote(TerminalInfoString(TERMINAL_DATA_PATH)) + "," +
         IntegerToString((long)(srv - gmt) / 60) + "," +
         IntegerToString(SymbolsTotal(false)) + "\n");
      FileClose(mh);
   }

   int total = SymbolsTotal(false);
   for(int li = 0; li < 15; li++)
   {
      string logical = g_logical[li];
      string aliases = g_aliases[li];
      int found = 0;
      for(int i = 0; i < total; i++)
      {
         string sym = SymbolName(i, false);
         string up = sym;
         StringToUpper(up);
         if(!MatchesAlias(up, aliases))
            continue;
         WriteSpec(h, logical, sym);
         found++;
      }
      if(found == 0)
      {
         FileWriteString(h, Quote(logical) + ",,NOT_FOUND,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,\n");
      }
      PrintFormat("SymbolSpecExport: %s matched %d symbols", logical, found);
   }
   FileClose(h);
   PrintFormat("SymbolSpecExport: wrote %s (%d symbols scanned)", InpOutFile, total);
}
//+------------------------------------------------------------------+
