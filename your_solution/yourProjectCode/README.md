# הקוד של The Trip Quest

## איך מריצים
צריך Python 3.9 ומעלה, ומפתח API של OpenAI, Google, Claude או כל ספק בפורמט של OpenAI.
מי שיש לו Claude Code מחובר במחשב יכול להשתמש בו במקום מפתח.

```bash
cd your_solution/yourProjectCode
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # פותחים וממלאים מודל, כתובת ומפתח
python -m trip_team.llm       # בדיקת חיבור למודל
python run_single.py          # הסוכן היחיד: ריצה אחת על s2 ואחריה ריצה אחת על s3
python run_team.py            # כל הצוות על ארבעת התרחישים. התוצאות נשמרות ב-your_solution/outputs
```

אפשר גם לבחור תרחיש ומספר ריצות: `python run_single.py s2 --times 3`, או תרחיש אחד לצוות: `python run_team.py s2`.

אם הספק מסרב לאכוף את מבנה ה-JSON, הקוד שולח את הבקשה שוב פעם אחת, כשהמבנה כתוב בפרומפט, והסירוב נרשם בלוג.

## מה רואים אחרי ריצה
התוכנית מודפסת בעברית, עם שמות במקום מזהים, ואחריה תוצאת הבודק הרשמי. את הטקסט בונה קוד (`trip_team/readable.py`) ולא מודל, והעלות מחושבת מקובצי הנתונים.
התשובה המקורית של המודל נשמרת כ-JSON ב-`runs/single_agent/<תרחיש>/answers.jsonl`.

## בדיקות
הבדיקות לא קוראות למודל ולא צריכות `.env`.
```bash
pip install pytest
pytest
```

## טוקנים ועלות בלוג
בכל שורה ב-`runs.jsonl` יש שלושה שדות, כפי שהספק דיווח. הם מסכמים את כל הניסיונות של הריצה, ו-`null` אומר שהספק לא דיווח.
- `input_tokens`: הטוקנים שנשלחו למודל, כולל קלט מהמטמון.
- `output_tokens`: הטוקנים שהמודל הפיק, כולל טוקנים של חשיבה אם הספק סופר אותם.
- `cost_usd`: העלות בדולרים. ב-Claude Code זו הערכה, ולא חיוב בפועל למי שמשתמש במנוי.
