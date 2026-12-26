//+------------------------------------------------------------------+
//|  FVG Engine — small helpers                                      |
//+------------------------------------------------------------------+
#ifndef FVG_UTILS_MQH
#define FVG_UTILS_MQH

string DirName(const int dir)
{
   if(dir > 0) return "LONG";
   if(dir < 0) return "SHORT";
   return "NONE";
}

string UpperStr(const string s)
  {
   string out = s;
   StringToUpper(out);
   return out;
  }

// True when cur is the base or quote currency leg of a 6-char FX symbol.
bool SymbolHasCurrency(const string sym, const string cur)
  {
   if(StringLen(sym) < 6 || StringLen(cur) != 3) return false;
   if(StringSubstr(sym, 0, 3) == cur) return true;
   if(StringSubstr(sym, 3, 3) == cur) return true;
   return false;
  }

double PipSize(const string sym)
{
   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   double point = SymbolInfoDouble(sym, SYMBOL_POINT);
   if(point <= 0.0) return 0.0;
   if(digits == 5 || digits == 3) return point * 10.0;
   return point;
}

double AskPrice(const string sym)
{
   return SymbolInfoDouble(sym, SYMBOL_ASK);
}

double BidPrice(const string sym)
{
   return SymbolInfoDouble(sym, SYMBOL_BID);
}

double CurrentSpreadPips(const string sym)
{
   double pip = PipSize(sym);
   if(pip <= 0.0) return 0.0;
   return (AskPrice(sym) - BidPrice(sym)) / pip;
}

int PriceDigits(const string sym)
{
   return (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
}

string TfName(const ENUM_TIMEFRAMES tf)
{
   string s = EnumToString(tf);
   StringReplace(s, "PERIOD_", "");
   return s;
}

double NormalizePrice(const string sym, const double price)
{
   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   return NormalizeDouble(price, digits);
}

double BodyHigh(const double open, const double close)
{
   return MathMax(open, close);
}

double BodyLow(const double open, const double close)
{
   return MathMin(open, close);
}

string CsvField(const string v)
{
   string s = v;
   StringReplace(s, "\"", "'");
   StringReplace(s, ",", ";");
   StringReplace(s, "\r", " ");
   StringReplace(s, "\n", " ");
   return "\"" + s + "\"";
}

string CsvField(const double v) { return DoubleToString(v, 8); }
string CsvField(const int v)    { return IntegerToString(v); }
string CsvField(const long v)   { return IntegerToString(v); }
string CsvField(const bool v)   { return v ? "1" : "0"; }

// Reject (reverse) an MqlRates array to ascending chronological order if needed.
void EnsureAscending(MqlRates &r[])
{
   int n = ArraySize(r);
   if(n < 2) return;
   if(r[0].time <= r[n - 1].time) return;
   for(int i = 0; i < n / 2; i++)
     {
      MqlRates tmp = r[i];
      r[i] = r[n - 1 - i];
      r[n - 1 - i] = tmp;
     }
}

#endif // FVG_UTILS_MQH
