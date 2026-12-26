//+------------------------------------------------------------------+
//|  FVG Engine — high-impact news classification (RULES §9.1)        |
//|  Shared by the EA (live/CSV calendar) and FVGCalendarExport.      |
//+------------------------------------------------------------------+
#ifndef FVG_NEWSCLASS_MQH
#define FVG_NEWSCLASS_MQH

#include "Types.mqh"
#include "Utils.mqh"

string NewsKindName(const int kind)
  {
   switch(kind)
     {
      case NEWS_KIND_FOMC_DECISION: return "FOMC_DECISION";
      case NEWS_KIND_FOMC_PRESSER:  return "FOMC_PRESSER";
      case NEWS_KIND_NFP:           return "NFP";
      case NEWS_KIND_CPI:           return "CPI";
      case NEWS_KIND_PPI:           return "PPI";
      default:                      return "";
     }
  }

bool IsLetterOrDigit(const ushort c)
  {
   return (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z');
  }

// Whole-word / token search inside an already uppercased string.
bool HasWord(const string upper, const string token)
  {
   int tlen = StringLen(token);
   if(tlen <= 0) return false;
   int start = 0;
   while(true)
     {
      int pos = StringFind(upper, token, start);
      if(pos < 0) return false;
      bool leftOk = (pos == 0) || !IsLetterOrDigit(StringGetCharacter(upper, pos - 1));
      int after = pos + tlen;
      bool rightOk = (after >= StringLen(upper)) || !IsLetterOrDigit(StringGetCharacter(upper, after));
      if(leftOk && rightOk) return true;
      start = pos + tlen;
     }
   return false;
  }

// Headline releases are national/aggregate only. If a country code is
// present, require the currency's home country; for EUR that means the
// Eurozone aggregate (EU), never a national release (DE/FR/ES/IT).
bool NewsCountryAllowed(const string cur, const string ctry)
  {
   if(cur == "" || ctry == "") return true;
   if(cur == "EUR") return ctry == "EU";
   if(cur == "USD") return ctry == "US";
   if(cur == "GBP") return ctry == "GB";
   if(cur == "JPY") return ctry == "JP";
   if(cur == "CHF") return ctry == "CH";
   if(cur == "CAD") return ctry == "CA";
   if(cur == "AUD") return ctry == "AU";
   if(cur == "NZD") return ctry == "NZ";
   return true;
  }

// Classify a calendar event name into the v0.3.2 high-impact set.
// Headline-only: exclusions cover derived/regional/component measures
// that could create extra blackout timestamps (ADP, private payrolls,
// Tokyo CPI, Cleveland Fed median CPI, national EUR releases, etc.).
// Returns NEWS_KIND_NONE for everything else.
int NewsKindFromName(const string eventName, const string currency="", const string country="")
  {
   string u = UpperStr(eventName);
   string cur = UpperStr(currency);
   string ctry = UpperStr(country);
   if(!NewsCountryAllowed(cur, ctry)) return NEWS_KIND_NONE;
   bool isUsd = (cur == "" || cur == "USD");
   bool isFedName = (StringFind(u, "FOMC") >= 0 ||
                     StringFind(u, "FEDERAL FUNDS RATE") >= 0 ||
                     StringFind(u, "FED INTEREST RATE") >= 0 ||
                     StringFind(u, "FEDERAL OPEN MARKET") >= 0 ||
                     StringFind(u, "FED FUNDS RATE") >= 0);

   // FOMC cluster (USD only): decision (incl. statement) and press conference.
   if(isUsd && isFedName)
     {
      if(StringFind(u, "MINUTES") >= 0) return NEWS_KIND_NONE;
      if(StringFind(u, "PRESS CONFERENCE") >= 0 || StringFind(u, "PRESSER") >= 0)
         return NEWS_KIND_FOMC_PRESSER;
      if(StringFind(u, "SPEAKS") >= 0 || StringFind(u, "SPEECH") >= 0 ||
         StringFind(u, "TESTIMONY") >= 0 || StringFind(u, "MEMBER") >= 0)
         return NEWS_KIND_NONE;
      if(StringFind(u, "STATEMENT") >= 0 || StringFind(u, "INTEREST RATE DECISION") >= 0 ||
         StringFind(u, "RATE DECISION") >= 0 || StringFind(u, "FEDERAL FUNDS RATE") >= 0 ||
         StringFind(u, "FED FUNDS RATE") >= 0)
         return NEWS_KIND_FOMC_DECISION;
      // Projections and anything else in the FOMC cluster are not decisions.
      return NEWS_KIND_NONE;
     }
   if(StringFind(u, "FOMC PRESS CONFERENCE") >= 0 || StringFind(u, "FOMC PRESSER") >= 0)
      return NEWS_KIND_FOMC_PRESSER;

   // NFP — US headline payrolls only; ADP and private payrolls are not NFP.
   if(StringFind(u, "ADP") >= 0) return NEWS_KIND_NONE;
   if(isUsd && StringFind(u, "PRIVATE") < 0 &&
      (StringFind(u, "NON-FARM PAYROLLS") >= 0 || StringFind(u, "NONFARM PAYROLLS") >= 0 ||
       HasWord(u, "NFP")))
      return NEWS_KIND_NFP;

   // CPI — national headline releases only.
   bool cpi = HasWord(u, "CPI") || HasWord(u, "HICP") ||
              StringFind(u, "CONSUMER PRICE INDEX") >= 0 ||
              StringFind(u, "HARMONISED INDEX OF CONSUMER PRICES") >= 0 ||
              StringFind(u, "HARMONIZED INDEX OF CONSUMER PRICES") >= 0;
   if(cpi)
     {
      // Regional/alternate measures that are not the national headline release.
      if(StringFind(u, "TOKYO") >= 0) return NEWS_KIND_NONE;
      if(StringFind(u, "CLEVELAND FED") >= 0) return NEWS_KIND_NONE;
      if(StringFind(u, "WEIGHTED MEDIAN") >= 0) return NEWS_KIND_NONE;
      if(StringFind(u, "TRIMMED MEAN") >= 0) return NEWS_KIND_NONE;
      return NEWS_KIND_CPI;
     }

   // PPI — producer prices incl. local headline names:
   // Japan CGPI (Corporate Goods Price Index) and Canada IPPI.
   bool ppi = HasWord(u, "PPI") || HasWord(u, "IPPI") ||
              StringFind(u, "PRODUCER PRICE INDEX") >= 0 ||
              StringFind(u, "CORPORATE GOODS PRICE INDEX") >= 0 ||
              StringFind(u, "INDUSTRIAL PRODUCT PRICE") >= 0;
   if(ppi) return NEWS_KIND_PPI;

   return NEWS_KIND_NONE;
  }

bool IsFomcKind(const int kind)
  {
   return kind == NEWS_KIND_FOMC_DECISION || kind == NEWS_KIND_FOMC_PRESSER;
  }

bool IsNfpCpiKind(const int kind)
  {
   return kind == NEWS_KIND_NFP || kind == NEWS_KIND_CPI;
  }

#endif // FVG_NEWSCLASS_MQH
