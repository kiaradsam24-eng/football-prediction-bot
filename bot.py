import os, sqlite3
from datetime import datetime
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = os.getenv("DB_PATH", "predictions.db")

def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS matches(
      id INTEGER PRIMARY KEY AUTOINCREMENT, kickoff TEXT, home TEXT, away TEXT,
      hs INTEGER, aws INTEGER, settled INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS predictions(
      user_id INTEGER, username TEXT, match_id INTEGER, hg INTEGER, ag INTEGER,
      points INTEGER, PRIMARY KEY(user_id, match_id));
    """)
    c.commit()
    return c

def admin(u): return ADMIN_ID and u.effective_user.id == ADMIN_ID

async def start(u, ctx):
    await u.message.reply_text(
      "⚽ لیگ پیش‌بینی رایگان!
"
      "/matches نمایش بازی‌ها
"
      "/predict شناسه گل_میزبان گل_میهمان
"
      "/my امتیاز من
/leaderboard جدول امتیازات

"
      "نتیجه دقیق: ۵ امتیاز | پیش‌بینی درست برد/مساوی: ۲ امتیاز. "
      "فقط امتیاز مجازی؛ بدون پول و جایزه مالی.")

async def matches(u, ctx):
    c=connect(); rows=c.execute("SELECT * FROM matches WHERE settled=0 ORDER BY kickoff").fetchall(); c.close()
    if not rows: return await u.message.reply_text("بازی بازی‌ای برای پیش‌بینی ثبت نشده.")
    await u.message.reply_text("\n".join(
      [f"⚽ بازی‌های باز:"]+[f"#{r['id']} | {r['kickoff']} | {r['home']} - {r['away']}" for r in rows]))

async def predict(u, ctx):
    if len(ctx.args)!=3: return await u.message.reply_text("فرمت: /predict شناسه گل_میزبان گل_میهمان\nمثال: /predict 2 2 1")
    try:
        mid,hg,ag=map(int,ctx.args)
        if min(hg,ag)<0 or max(hg,ag)>30: raise ValueError
    except ValueError: return await u.message.reply_text("شناسه و گل‌ها باید عدد صحیح باشند؛ گل بین ۰ تا ۳۰.")
    c=connect(); m=c.execute("SELECT * FROM matches WHERE id=? AND settled=0",(mid,)).fetchone()
    if not m: c.close(); return await u.message.reply_text("بازی پیدا نشد یا نتیجه‌اش ثبت شده.")
    x=u.effective_user
    c.execute("""INSERT INTO predictions VALUES(?,?,?,?,?,NULL)
      ON CONFLICT(user_id,match_id) DO UPDATE SET username=excluded.username,hg=excluded.hg,ag=excluded.ag""",
      (x.id,x.username or x.full_name,mid,hg,ag))
    c.commit(); c.close()
    await u.message.reply_text(f"✅ ثبت شد: {m['home']} {hg} - {ag} {m['away']}")

async def my(u,ctx):
    c=connect(); uid=u.effective_user.id
    total=c.execute("SELECT COALESCE(SUM(points),0) p FROM predictions WHERE user_id=?",(uid,)).fetchone()["p"]
    rows=c.execute("""SELECT p.*,m.home,m.away FROM predictions p JOIN matches m ON m.id=p.match_id
                      WHERE p.user_id=? ORDER BY m.id DESC LIMIT 10""",(uid,)).fetchall(); c.close()
    lines=[f"🏅 امتیاز کل: {total}"]
    for r in rows: lines.append(f"{r['home']} {r['hg']}-{r['ag']} {r['away']} | "+("در انتظار نتیجه" if r["points"] is None else f"{r['points']} امتیاز"))
    await u.message.reply_text("\n".join(lines))

async def leaderboard(u,ctx):
    c=connect(); rows=c.execute("""SELECT username,SUM(points) total FROM predictions
      WHERE points IS NOT NULL GROUP BY user_id,username ORDER BY total DESC LIMIT 20""").fetchall(); c.close()
    if not rows: return await u.message.reply_text("هنوز امتیازی ثبت نشده.")
    await u.message.reply_text("🏆 جدول امتیازات\n"+"\n".join(f"{i}. {r['username'] or 'کاربر'} — {r['total']} امتیاز" for i,r in enumerate(rows,1)))

async def addmatch(u,ctx):
    if not admin(u): return await u.message.reply_text("فقط مدیر بات می‌تواند بازی اضافه کند.")
    if len(ctx.args)<4: return await u.message.reply_text("فرمت: /addmatch تاریخ ساعت نام_میزبان نام_میهمان\nمثال: /addmatch 2026-12-10 20:30 Arsenal Real_Madrid")
    date,time=ctx.args[:2]
    try: datetime.strptime(date+" "+time,"%Y-%m-%d %H:%M")
    except ValueError: return await u.message.reply_text("تاریخ YYYY-MM-DD و ساعت HH:MM باشد.")
    home=" ".join(ctx.args[2:-1]).replace("_"," "); away=ctx.args[-1].replace("_"," ")
    c=connect(); cur=c.execute("INSERT INTO matches(kickoff,home,away) VALUES(?,?,?)",(date+" "+time,home,away)); c.commit(); mid=cur.lastrowid; c.close()
    await u.message.reply_text(f"✅ بازی #{mid} ثبت شد: {home} - {away}")

async def result(u,ctx):
    if not admin(u): return await u.message.reply_text("فقط مدیر بات می‌تواند نتیجه ثبت کند.")
    if len(ctx.args)!=3: return await u.message.reply_text("فرمت: /result شناسه گل_میزبان گل_میهمان")
    try: mid,hg,ag=map(int,ctx.args); assert min(hg,ag)>=0
    except Exception: return await u.message.reply_text("ورودی نامعتبر است.")
    c=connect(); m=c.execute("SELECT * FROM matches WHERE id=?",(mid,)).fetchone()
    if not m: c.close(); return await u.message.reply_text("بازی پیدا نشد.")
    if m["settled"]: c.close(); return await u.message.reply_text("نتیجه قبلاً ثبت شده.")
    actual=(hg>ag)-(hg<ag)
    for p in c.execute("SELECT * FROM predictions WHERE match_id=?",(mid,)).fetchall():
        guess=(p["hg"]>p["ag"])-(p["hg"]<p["ag"])
        pts=5 if (p["hg"],p["ag"])==(hg,ag) else (2 if guess==actual else 0)
        c.execute("UPDATE predictions SET points=? WHERE user_id=? AND match_id=?",(pts,p["user_id"],mid))
    c.execute("UPDATE matches SET hs=?,aws=?,settled=1 WHERE id=?",(hg,ag,mid)); c.commit(); c.close()
    await u.message.reply_text(f"🏁 نتیجه ثبت شد: {m['home']} {hg}-{ag} {m['away']}\nامتیازها محاسبه شدند.")

def main():
    if not TOKEN: raise RuntimeError("متغیر BOT_TOKEN تنظیم نشده است.")
    connect().close()
    app=Application.builder().token(TOKEN).build()
    for name,fn in [("start",start),("matches",matches),("predict",predict),("my",my),("leaderboard",leaderboard),("addmatch",addmatch),("result",result)]:
        app.add_handler(CommandHandler(name,fn))
    print("Bot is running...")
    app.run_polling()

if __name__=="__main__": main()
