MONKz GLORY - Railway (sirf apne use ke liye)

DEPLOY
1. Is folder ke saare files ko apni GitHub repo me daalo (ya Railway CLI se upload karo).
2. railway.com -> New Project -> Deploy from GitHub repo -> repo chuno. Dockerfile apne aap detect hoga.
3. Service -> Variables me ye daalo:
     AUTH_TOKEN      = koi lamba password (min 8 chars)  <-- ye web terminal ka password hai
     ADMIN_PASSWORD  = apna alag password (main.py ka default "MONKz" hai, badal do)
4. Service -> Settings -> Volumes -> New Volume, mount path:  /data
   (isse accounts.json / token_cache.json etc. redeploy ke baad bhi bache rahenge)
5. Service -> Settings -> Networking -> Generate Domain.
6. Domain kholo -> AUTH_TOKEN daalo -> terminal wahi wizard dikhayega jaisa Termux/APK me.

USE
- RESTART / STOP buttons upar hain. Bot band ho jaye to koi bhi line type karne par ya RESTART dabane par dobara chalta hai.
- Bot Railway par 24x7 chalta rahega, phone band ho tab bhi.
- Logs: Railway dashboard -> Deployments bhi dekh sakte ho.

NOTE
- Railway free trial credit limited hota hai; 24x7 ke liye paid plan lag sakta hai.
- AUTH_TOKEN kisi ko mat do, warna wo tumhara bot control kar sakta hai.
