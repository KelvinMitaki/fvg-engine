//+------------------------------------------------------------------+
//|  FVG Engine — New York clock, DST and server-time conversion     |
//|  All trading windows are America/New_York local time (DST auto). |
//|  Broker server clock is configurable (Pepperstone = EET:         |
//|  UTC+2 winter / UTC+3 summer, EU DST rules).                     |
//+------------------------------------------------------------------+
#ifndef FVG_NYTIME_MQH
#define FVG_NYTIME_MQH

long g_srvStdOffsetSec = 7200; // default UTC+2
bool g_srvEuDst = true;

datetime MakeDate(const int y, const int m, const int d,
                  const int h = 0, const int mi = 0, const int s = 0)
{
   MqlDateTime dt;
   dt.year = y;
   dt.mon = m;
   dt.day = d;
   dt.hour = h;
   dt.min = mi;
   dt.sec = s;
   dt.day_of_week = 0;
   dt.day_of_year = 0;
   return StructToTime(dt);
}

int DowOfDate(const int y, const int m, const int d)
{
   MqlDateTime dt;
   TimeToStruct(MakeDate(y, m, d), dt);
   return dt.day_of_week; // 0 = Sunday
}

int DaysInMonth(const int y, const int m)
{
   datetime a = MakeDate(y, m, 1);
   int ny = y, nm = m + 1;
   if(nm > 12) { nm = 1; ny = y + 1; }
   datetime b = MakeDate(ny, nm, 1);
   return (int)((b - a) / 86400);
}

// Weekday: 0=Sunday ... 6=Saturday; nth >= 1
int NthWeekdayOfMonth(const int y, const int m, const int weekday, const int nth)
{
   int firstDow = DowOfDate(y, m, 1);
   int first = 1 + ((weekday - firstDow + 7) % 7);
   return first + (nth - 1) * 7;
}

int LastWeekdayOfMonth(const int y, const int m, const int weekday)
{
   int dim = DaysInMonth(y, m);
   int lastDow = DowOfDate(y, m, dim);
   return dim - ((lastDow - weekday + 7) % 7);
}

// US DST: 2nd Sunday March 02:00 local (07:00 UTC) -> 1st Sunday Nov 02:00 local (06:00 UTC)
datetime UsDstStartUtc(const int y)
{
   return MakeDate(y, 3, NthWeekdayOfMonth(y, 3, 0, 2), 7, 0, 0);
}
datetime UsDstEndUtc(const int y)
{
   return MakeDate(y, 11, NthWeekdayOfMonth(y, 11, 0, 1), 6, 0, 0);
}

bool IsUsDstUtc(const datetime utc)
{
   MqlDateTime dt;
   TimeToStruct(utc, dt);
   return utc >= UsDstStartUtc(dt.year) && utc < UsDstEndUtc(dt.year);
}

// EU DST: last Sunday March 01:00 UTC -> last Sunday October 01:00 UTC
datetime EuDstStartUtc(const int y)
{
   return MakeDate(y, 3, LastWeekdayOfMonth(y, 3, 0), 1, 0, 0);
}
datetime EuDstEndUtc(const int y)
{
   return MakeDate(y, 10, LastWeekdayOfMonth(y, 10, 0), 1, 0, 0);
}

bool IsEuDstUtc(const datetime utc)
{
   MqlDateTime dt;
   TimeToStruct(utc, dt);
   return utc >= EuDstStartUtc(dt.year) && utc < EuDstEndUtc(dt.year);
}

// utc is a real UTC timestamp; returns NY local wall-clock as datetime value
datetime UtcToNy(const datetime utc)
{
   return utc - (IsUsDstUtc(utc) ? 4 * 3600 : 5 * 3600);
}

// ny is a NY local wall-clock value; returns real UTC
datetime NyToUtc(const datetime ny)
{
   MqlDateTime dt;
   TimeToStruct(ny, dt);
   datetime s = MakeDate(dt.year, 3, NthWeekdayOfMonth(dt.year, 3, 0, 2), 2, 0, 0);
   datetime e = MakeDate(dt.year, 11, NthWeekdayOfMonth(dt.year, 11, 0, 1), 2, 0, 0);
   return ny + ((ny >= s && ny < e) ? 4 * 3600 : 5 * 3600);
}

void NyTimeInit(const int srvStdOffsetMin, const bool srvEuDst)
{
   g_srvStdOffsetSec = (long)srvStdOffsetMin * 60;
   g_srvEuDst = srvEuDst;
}

// server timestamp (broker wall-clock value) -> UTC
datetime ServerToUtc(const datetime srv)
{
   datetime u = (datetime)((long)srv - g_srvStdOffsetSec);
   if(!g_srvEuDst) return u;
   for(int i = 0; i < 3; i++)
     {
      datetime un = (datetime)((long)srv - g_srvStdOffsetSec - (IsEuDstUtc(u) ? 3600 : 0));
      if(un == u) break;
      u = un;
     }
   return u;
}

datetime ServerToNy(const datetime srv)
{
   return UtcToNy(ServerToUtc(srv));
}

// real UTC timestamp -> broker server wall-clock value
datetime UtcToServer(const datetime utc)
{
   long off = g_srvStdOffsetSec + ((g_srvEuDst && IsEuDstUtc(utc)) ? 3600 : 0);
   return (datetime)((long)utc + off);
}

int NyMinutesOfDay(const datetime ny)
{
   MqlDateTime dt;
   TimeToStruct(ny, dt);
   return dt.hour * 60 + dt.min;
}

int NyDayKey(const datetime ny)
{
   MqlDateTime dt;
   TimeToStruct(ny, dt);
   return dt.year * 10000 + dt.mon * 100 + dt.day;
}

datetime NyDayStart(const datetime ny)
{
   MqlDateTime dt;
   TimeToStruct(ny, dt);
   return MakeDate(dt.year, dt.mon, dt.day, 0, 0, 0);
}

string NyTimeStr(const datetime ny)
{
   return TimeToString(ny, TIME_DATE | TIME_SECONDS);
}

#endif // FVG_NYTIME_MQH
