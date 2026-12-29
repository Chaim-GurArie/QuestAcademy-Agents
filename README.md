# The Trip Quest: צוות סוכני AI שמתכנן טיול

בניתי צוות של חמישה סוכנים שמתכנן טיול של 5 ימים לחמישה אנשים. שני סוכנים מתכננים, שניים בודקים ורשאים לפסול, וסוכן הנסיעות מנהל. כשאי אפשר לעמוד בכל האילוצים, הצוות מציג חלופות מלאות ושואל את נועה.

**כלים:** Python, ומודל שפה דרך API בפורמט של OpenAI. המודל מציע ומנמק, והקוד בודק עלויות ואילוצים.

**איך מריצים** (Python 3.9 ומעלה):
```bash
cd your_solution/yourProjectCode
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env     # ממלאים מודל, כתובת ומפתח
python run_team.py
```

| תרחיש | סטטוס | עלות (ש"ח) | תקציב (ש"ח) | סבבים | `validate.py` |
|---|---|---|---|---|---|
| [s1: יוצאים לדרך](your_solution/outputs/trip_plan_s1.md) | `feasible` | 20,160 | 38,000 | 1 | עבר, עם הערה שלא הייתה פסילה |
| [s2: סוף שבוע עמוס](your_solution/outputs/trip_plan_s2.md) | `feasible` | 17,465 | 17,500 | 3 | עבר |
| [s3: האותיות הקטנות](your_solution/outputs/trip_plan_s3.md) | `feasible` | 20,155 | 30,000 | 2 | עבר |
| [s4: דרישות ההנהלה](your_solution/outputs/trip_plan_s4.md) | `infeasible`, 3 חלופות | לונדון 25,110, אילת 16,955, אתונה בלי יעל 16,085 | 17,000 | לונדון 3, אילת 1, אתונה 2 | עבר |

**מה הצוות נותן לעומת סוכן יחיד:** באותו מודל, הצוות עמד בכל הכללים ב-18 מתוך 18 ריצות, והסוכן היחיד ב-15. הצוות לא שכח אף ארוחה אפשרית, והסוכן היחיד השאיר בממוצע כ-5 ימים בלי ארוחה בכל טיול. המחיר: בממוצע כ-11 קריאות למודל במקום אחת, כ-47 כשצריך לבנות חלופות, וטיול יקר בכ-7%. רוב השיפור בטיול בא מהנתונים ומהבדיקות בקוד. החלוקה לסוכנים נתנה הסברים נכונים יותר: הסבר שגוי נמצא ב-2 מתוך 12 תוכניות של הצוות, וב-11 מתוך 12 של הסוכן היחיד. [ההשוואה המלאה](your_solution/comparison.md).

הרצתי את התוצרים עם claude-haiku-5-5 דרך Claude Code במחשב שלי, בסקריפט זמני שלא נמצא בריפו. הקוד עצמו עובד רק דרך API. [ההסבר המלא](your_solution/yourProjectCode/README.md#הריצות-שהוגשו). הרצה חוזרת תיתן טיול אחר, כי מודל לא עונה אותו דבר פעמיים.

**מה יש כאן:** [שלב 1: סוכן יחיד וכשלים](your_solution/stage1-single-agent/) · [שלב 2: תכנון הצוות](your_solution/stage2-team-design/) · [שלב 3: כל סוכן לבד](your_solution/stage3-agents/) · [שלב 4: סוכן הנסיעות](your_solution/stage4-travel-agent/) · [התוצרים](your_solution/outputs/) · [הקוד](your_solution/yourProjectCode/README.md) · [השוואה לסוכן היחיד ומגבלות](your_solution/comparison.md)

© החומרים ב-`instructions_and_data/` הם קניינה של Place IL, ולא שיניתי אותם.
