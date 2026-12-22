# Azure Cloud Shell Desktop

שולחן עבודה גרפי של **Google Chrome** שרץ ישירות בתוך Azure Cloud Shell, ונפתח דרך הפורט המקומי של Cloud Shell.

**אין בפרויקט הזה Azure VM, Docker, Dev Tunnel, SSH tunnel או שירות חיצוני שמתווך את החיבור.**

## איך זה עובד

- Chrome רץ בתוך Azure Cloud Shell על Xvfb (מסך וירטואלי בגודל 1280×800).
- `desktop_server.py` מצלם את המסך ושולח אותו לממשק HTML באמצעות WebSocket; לחיצות ומקשים נשלחים חזרה למסך הווירטואלי.
- השרת מאזין בפורט `6080` בתוך סביבת Cloud Shell על `0.0.0.0`, כדי ש-Web Preview המובנה יוכל להגיע אליו. אין הקצאת כתובת IP ציבורית או פתיחת פורט ב-NSG; הגישה מתבצעת דרך Web Preview של Cloud Shell.
- פותחים את הפורט דרך **Azure Cloud Shell → Web Preview → Open port 6080**. זהו מנגנון Web Preview המובנה של Azure Cloud Shell, ולא Dev Tunnel חיצוני.
- תעבורת האתרים ש-Chrome פותח יוצאת מתוך רשת Azure Cloud Shell, ולא מתוך מכונת Azure נפרדת.
- פרופיל Chrome נשמר תחת `$HOME/.cloud-desktop/profile`.

## התקנה והפעלה

פתח Azure Cloud Shell במצב **Bash**. מומלץ להשתמש ב-Cloud Shell עם Storage account כדי שקובצי `$HOME` יישמרו בין סשנים.

```bash
git clone https://github.com/MEIRMEIR513/500.git
cd 500
chmod +x ./*.sh
./setup.sh
./start.sh
```

`setup.sh` מתקין את הרכיבים במרחב המשתמש בלבד:

- micromamba וספריות X11/Xvfb דרך conda-forge;
- Python, Pillow, aiohttp ו-python-xlib;
- Google Chrome Stable באמצעות `@puppeteer/browsers`.

אין צורך ב-`sudo` ואין שימוש ב-Docker.

## פתיחת המסך

1. השאר את `./start.sh` רץ בטרמינל.
2. בסרגל Cloud Shell לחץ **Web Preview**.
3. בחר **Open port** והזן `6080`.
4. הממשק אמור להתחבר אוטומטית, ללא סיסמה.

לצורך Web Preview, השרת מאזין בתוך סביבת Cloud Shell על `0.0.0.0`. אין לפתוח את הפורט ב-NSG או להקצות לו כתובת ציבורית.

## פקודות

```bash
./status.sh   # בדיקת מצב השרת
./stop.sh     # עצירת Chrome, Xvfb ושרת המסך
```

אפשר גם לעצור את `./start.sh` באמצעות `Ctrl+C` באותו טרמינל.

שינויי תצורה:

```bash
DESKTOP_PORT=6080 DESKTOP_WIDTH=1280 DESKTOP_HEIGHT=800 ./start.sh
```

אפשר להגדיר אתר פתיחה:

```bash
START_URL='https://example.com' ./start.sh
```

## מגבלות חשובות של Azure Cloud Shell

Azure Cloud Shell הוא סביבת ניהול אינטראקטיבית, לא שרת Desktop קבוע:

- הסשן מסתיים אחרי 20 דקות ללא פעילות אינטראקטיבית, ותהליכים ארוכי-טווח עשויים להיעצר ללא הודעה.
- אין הרשאות `sudo` ואין תמיכה בהרצת Docker daemon.
- קובצי `$HOME` נשמרים בין סשנים רק כאשר Cloud Shell מוגדר עם אחסון מתמיד; בלי אחסון כזה, סביבת הקבצים עלולה להימחק בסיום הסשן.
- שירות המחשוב של Cloud Shell ניתן ללא עלות, אך חשבון האחסון של Cloud Shell עשוי להיות מחויב לפי תעריף Azure Files.

לכן הפרויקט מיועד לשימוש אינטראקטיבי בזמן שסשן Cloud Shell פעיל. הוא אינו מבטיח Desktop זמין 24/7.

## אבטחה

- לצורך בדיקת החיבור, אימות ה-WebSocket כבוי. אין להעביר את כתובת ה-Web Preview לאחרים; לאחר סיום הבדיקה מומלץ להחזיר אימות.
- אין Dev Tunnel, אין SSH tunnel ואין פתיחת פורט ציבורי.
- `--no-sandbox` נדרש בחלק מסביבות ה-container של Cloud Shell; לכן מומלץ להשתמש בפרופיל Chrome זה לגלישה ייעודית ולא לשמור בו פרטי גישה רגישים.

## קבצים

- `setup.sh` — התקנת כלים וספריות user-space.
- `start.sh` — הפעלת Xvfb, Chrome ושרת ה-Desktop.
- `stop.sh` — עצירה מסודרת.
- `status.sh` — בדיקת מצב.
- `desktop_server.py` — שירות התמונה והקלט.
- `web/index.html` — ממשק Desktop בדפדפן.

## מקורות

- [Azure Cloud Shell FAQ ומגבלות](https://learn.microsoft.com/en-us/azure/cloud-shell/faq-troubleshooting)
- [Azure Cloud Shell Web Preview](https://learn.microsoft.com/en-us/azure/cloud-shell/use-the-shell-window)
