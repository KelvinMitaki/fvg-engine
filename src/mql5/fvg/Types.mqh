//+------------------------------------------------------------------+
//|  FVG Engine — shared types (v0.3.2 rulebook)                    |
//+------------------------------------------------------------------+
#ifndef FVG_TYPES_MQH
#define FVG_TYPES_MQH

#define DIR_NONE  0
#define DIR_BULL  1
#define DIR_BEAR -1

enum ENUM_FVG_BOUNDS
  {
   FVG_WICK = 0,   // zone = high(c1) .. low(c3)
   FVG_BODY = 1    // zone = body high(c1) .. body low(c3)
  };

enum ENUM_OB_RANK
  {
   OB_RANK_BODY   = 0, // rank by body extreme
   OB_RANK_CANDLE = 1  // rank by candle extreme
  };

enum ENUM_OB_WINDOW
  {
   OB_WINDOW_HTF_TAP  = 0, // from HTF FVG tap
   OB_WINDOW_PIVOT    = 1  // from MSS swing
  };

enum ENUM_WICK_POLICY
  {
   WICK_CLOSED_BARS     = 0, // default: judge validity on closed HTF bars only
   WICK_WAIT_HTF_CLOSE  = 1,
   WICK_WAIT_RETURN_INSIDE = 2
  };

enum ENUM_HTF_SCOPE
  {
   HTF_SCOPE_ALL_VALID = 0,
   HTF_SCOPE_ON_PATH   = 1,
   HTF_SCOPE_WITHIN_ATR = 2
  };

enum ENUM_ENTRY_FVG_WINDOW
  {
   EFVG_SINCE_HTF_TAP   = 0,
   EFVG_SINCE_MSS_SWING = 1,
   EFVG_ANY_VALID       = 2
  };

enum ENUM_RETRACE_MODE
  {
   RTRACE_LIMIT      = 0,
   RTRACE_WAIT_CLOSE = 1
  };

enum ENUM_NEWS_SOURCE
  {
   NEWS_NONE = 0,
   NEWS_LIVE = 1,
   NEWS_CSV  = 2
  };

enum ENUM_NEWS_FAIL
  {
   NEWS_FAIL_CLOSED = 0,
   NEWS_FAIL_OPEN   = 1
  };

enum ENUM_SESSION
  {
   SESSION_ASIA = 0,
   SESSION_PRELONDON = 1,
   SESSION_LONDON = 2,
   SESSION_LUNCH = 3,
   SESSION_NY = 4,
   SESSION_LATE_LONDON = 5,
   SESSION_AFTER = 6
  };

struct FvgZone
  {
   int      dir;          // +1 bull, -1 bear
   int      tf;           // ENUM_TIMEFRAMES as int
   datetime formTime;     // open time of c3
   datetime confirmTime;  // close time of c3
   double   top;          // upper boundary
   double   bottom;       // lower boundary
   bool     validNow;
   datetime invalidTime;  // 0 while valid
   int      touches;
   datetime firstTouchTime;
   datetime lastTouchTime;
   bool     reclaimed;
  };

struct MssEvent
  {
   bool     found;
   int      dir;
   int      swingIndex;
   int      confirmIndex;
   datetime swingTime;
   double   swingPrice;
   datetime confirmTime;  // open time of confirming bar
   datetime confirmClose; // close time of confirming bar
   double   confirmClosePrice;
  };

struct ObInfo
  {
   bool     found;
   int      barIndex;
   datetime time;
   double   bodyLow;
   double   bodyHigh;
   double   low;
   double   high;
  };

struct DolLevel
  {
   double   price;
   datetime anchorTime;
   string   label;
   bool     untaken;
  };

struct MqlBar       // compact closed bar for synthetic tests
  {
   datetime time;
   double   open;
   double   high;
   double   low;
   double   close;
  };

#endif // FVG_TYPES_MQH
