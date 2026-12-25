//+------------------------------------------------------------------+
//|  FVG Engine — NY session windows (RULES §8)                      |
//|  Asian 17:00-00:59 never; entries 01:00-13:00 NY;                |
//|  FOMC press-conference window 14:31-15:00 NY (policy in engine). |
//+------------------------------------------------------------------+
#ifndef FVG_SESSIONS_MQH
#define FVG_SESSIONS_MQH

#define MIN_PRELONDON   60    // 01:00
#define MIN_LONDON     120    // 02:00
#define MIN_LUNCH      300    // 05:00
#define MIN_NY         420    // 07:00
#define MIN_LATE_LONDON 660   // 11:00
#define MIN_TRADE_END  780    // 13:00
#define MIN_FOMC_START 871    // 14:31
#define MIN_FOMC_END   900    // 15:00
#define MIN_ASIA_START 1020   // 17:00
#define MIN_DAY_END    1440

ENUM_SESSION SessionAt(const int minOfDay)
{
   if(minOfDay >= MIN_ASIA_START || minOfDay < MIN_PRELONDON) return SESSION_ASIA;
   if(minOfDay < MIN_LONDON)      return SESSION_PRELONDON;
   if(minOfDay < MIN_LUNCH)       return SESSION_LONDON;
   if(minOfDay < MIN_NY)          return SESSION_LUNCH;
   if(minOfDay < MIN_LATE_LONDON) return SESSION_NY;
   if(minOfDay < MIN_TRADE_END)   return SESSION_LATE_LONDON;
   return SESSION_AFTER;
}

string SessionName(const ENUM_SESSION s)
{
   switch(s)
     {
      case SESSION_ASIA:        return "ASIA";
      case SESSION_PRELONDON:   return "PRELONDON";
      case SESSION_LONDON:      return "LONDON";
      case SESSION_LUNCH:       return "LUNCH";
      case SESSION_NY:          return "NY";
      case SESSION_LATE_LONDON: return "LATE_LONDON";
      default:                  return "AFTER";
     }
}

// Regular entry window [01:00, 13:00) NY; half-open by default.
bool InRegularEntryWindow(const int minOfDay, const bool endInclusive = false)
{
   if(endInclusive) return minOfDay >= MIN_PRELONDON && minOfDay <= MIN_TRADE_END;
   return minOfDay >= MIN_PRELONDON && minOfDay < MIN_TRADE_END;
}

bool InFomcEntryWindow(const int minOfDay, const bool endInclusive = false)
{
   if(endInclusive) return minOfDay >= MIN_FOMC_START && minOfDay <= MIN_FOMC_END;
   return minOfDay >= MIN_FOMC_START && minOfDay < MIN_FOMC_END;
}

#endif // FVG_SESSIONS_MQH
