"""Generate the Persian run guide PDF (requires reportlab, arabic-reshaper, python-bidi)."""
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Preformatted, PageBreak

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs"
DOCS_DIR.mkdir(exist_ok=True)
FONT = Path(r"C:\Windows\Fonts\tahoma.ttf")
if not FONT.exists():
    FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
pdfmetrics.registerFont(TTFont("GuideFont", str(FONT)))

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="FaTitle", fontName="GuideFont", fontSize=21, leading=31,
                          alignment=TA_RIGHT, textColor=colors.HexColor("#174a70"), spaceAfter=12))
styles.add(ParagraphStyle(name="FaHead", fontName="GuideFont", fontSize=14, leading=23,
                          alignment=TA_RIGHT, textColor=colors.HexColor("#174a70"), spaceBefore=14, spaceAfter=5))
styles.add(ParagraphStyle(name="FaBody", fontName="GuideFont", fontSize=10, leading=18,
                          alignment=TA_RIGHT, spaceAfter=7))
styles.add(ParagraphStyle(name="CodeBlock", fontName="Courier", fontSize=8.5, leading=12,
                          alignment=TA_LEFT, backColor=colors.HexColor("#f1f5f8"),
                          borderColor=colors.HexColor("#d8e1e8"), borderWidth=.5,
                          borderPadding=7, spaceBefore=3, spaceAfter=8))

story = []
def fa(text, style="FaBody"):
    shaped = get_display(arabic_reshaper.reshape(text))
    story.append(Paragraph(shaped, styles[style]))

def code(text):
    story.append(Preformatted(text, styles["CodeBlock"]))

fa("راهنمای فارسی اجرای تحلیل‌گر موسیقی", "FaTitle")
fa("این پروژه فایل‌های صوتی را اسکن می‌کند، گام موسیقایی، تمپو، زمان ضرب‌ها، رخدادهای شروع صدا و میزان موسیقی را تخمین می‌زند و نتیجه را در PostgreSQL ذخیره می‌کند. این راهنما نصب محلی و اجرای Docker را توضیح می‌دهد.")
fa("خروجی‌های موسیقایی تخمینی هستند. تشخیص میزان ممکن است به‌دلیل ابهام ریتمی خالی باشد. مقدار اطمینان، احتمال آماری نیست.")

fa("۱. پیش‌نیازها", "FaHead")
fa("برای اجرای محلی به Python نسخه ۳.۱۰ یا بالاتر و PostgreSQL نیاز دارید. برای فایل‌های فشرده ممکن است FFmpeg لازم باشد. برای Docker، Docker Desktop یا Docker Engine به‌همراه Docker Compose نصب باشد.")
fa("تمپو به نزدیک‌ترین عدد صحیح BPM گرد می‌شود و به‌صورت INTEGER ذخیره می‌شود؛ محاسبه داخلی ضرب‌ها برای حفظ دقت از مقدار اعشاری استفاده می‌کند.")
fa("۲. آماده‌سازی پایگاه‌داده", "FaHead")
fa("برای پایگاه‌داده تازه، از پوشه پروژه فایل database/schema.sql را اجرا کنید:")
code('psql "postgresql://USER:PASSWORD@HOST:5432/DBNAME" -v ON_ERROR_STOP=1 -f database/schema.sql')
fa("برای پایگاه‌داده موجود، اگر مهاجرت تمپو قبلاً انجام نشده، database/migrations/migration_tempo.sql را اجرا کنید. برای ستون‌های میزان، database/migrations/migration_time_signature.sql را اجرا کنید:")
code('psql "postgresql://USER:PASSWORD@HOST:5432/DBNAME" -v ON_ERROR_STOP=1 -f database/migrations/migration_tempo.sql\npsql "postgresql://USER:PASSWORD@HOST:5432/DBNAME" -v ON_ERROR_STOP=1 -f database/migrations/migration_time_signature.sql')
fa("مهاجرت‌ها داده‌های قبلی را حذف نمی‌کنند. هر فایل را یک‌بار روی همان پایگاه‌داده‌ای اجرا کنید که برنامه به آن وصل می‌شود.")
fa("برای تبدیل ستون tempo_bpm موجود از اعشاری به عدد صحیح، database/migrations/migration_tempo_integer.sql را نیز یک‌بار اجرا کنید. مقادیر قبلی به نزدیک‌ترین BPM گرد می‌شوند:")
code('psql "postgresql://USER:PASSWORD@HOST:5432/DBNAME" -v ON_ERROR_STOP=1 -f database/migrations/migration_tempo_integer.sql')

fa("۳. اجرای محلی با Python", "FaHead")
fa("در config.ini مسیر پوشه موسیقی و نشانی PostgreSQL را وارد کنید. از نگهداری رمز واقعی در مخزن عمومی خودداری کنید. سپس در ترمینال اجرا کنید:")
code('cd C:\\Users\\Ha-dalaei\\Desktop\\analyzer\npython -m pip install -r requirements.txt\npython analyzer.py')
fa("برای انتخاب پوشه یا مدت تحلیل، گزینه‌های زیر را به‌کار ببرید:")
code('python analyzer.py --root "D:\\Music"\npython analyzer.py --analysis-seconds 900')
fa("برنامه به‌طور معمول فایل‌هایی را که اندازه و زمان تغییرشان مثل رکورد ذخیره‌شده است رد می‌کند. پس از افزودن ستون‌های جدید یا برای محاسبه مجدد همه فایل‌ها، از این دستور استفاده کنید:")
code("python analyzer.py --force")

story.append(PageBreak())
fa("۴. اجرا با Docker Compose", "FaHead")
fa("در پوشه پروژه، فایل .env بسازید و مسیر پوشه موسیقی و نشانی پایگاه‌داده را در آن قرار دهید:")
code('MUSIC_DIR=D:/Music\nDATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME')
fa("در Windows مسیر پوشه را با اسلش رو به جلو بنویسید، مانند D:/Music. فایل .env در .dockerignore مستثنا شده و نباید به مخزن عمومی افزوده شود. اگر PostgreSQL روی رایانه میزبان اجرا می‌شود، از نام میزبان قابل دسترس کانتینر استفاده کنید؛ در Docker Desktop معمولاً host.docker.internal به‌جای localhost کار می‌کند.")
fa("ساخت image و اجرای تحلیل:")
code("docker compose up --build")
fa("تنظیم پیش‌فرض Compose شامل --force است تا در اجراهای نسخه جدید، فایل‌های بدون تغییر نیز دوباره پردازش شوند. برای اجرای عادی، خط command: [\"--force\"] را از compose.yaml بردارید. پوشه موسیقی در کانتینر فقط‌خواندنی است و گزارش‌ها در پوشه logs پروژه ذخیره می‌شوند.")
fa("برای اجرای پوشه دیگری، مقدار MUSIC_DIR را در .env تغییر دهید. برای توقف اجرای Compose، Ctrl+C بزنید؛ برای پاک‌کردن کانتینر متوقف‌شده:")
code("docker compose down")

fa("۵. پایگاه‌داده و ستون‌های خروجی", "FaHead")
fa("نتایج در جدول audio_analysis ذخیره می‌شوند. time_signature میزان تشخیص‌داده‌شده مانند 4/4 است؛ time_signature_confidence فاصله امتیاز تخمینی از گزینه بعدی را نگه می‌دارد و meter_analysis گزارش الگوریتم است. اطمینان احتمال آماری نیست. اگر شواهد ریتمی کافی نباشد یا گزینه‌ها مبهم باشند، time_signature تهی می‌ماند.")
fa("۶. عیب‌یابی", "FaHead")
fa("اگر اتصال پایگاه‌داده برقرار نشد، DATABASE_URL، دسترسی شبکه، نام پایگاه‌داده و اجرای مهاجرت‌ها را بررسی کنید. اگر فایل صوتی باز نشد، فرمت فایل و نصب FFmpeg را بررسی کنید. در Docker گزارش‌ها در logs/analyzer.log و خروجی اجرای کانتینر در ترمینال دیده می‌شوند. برنامه پس از خطای یک فایل، پردازش فایل‌های بعدی را ادامه می‌دهد و در پایان کد خروج غیرصفر می‌دهد.")

def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("GuideFont", 8)
    canvas.setFillColor(colors.HexColor("#637381"))
    label = get_display(arabic_reshaper.reshape(f"راهنمای اجرا  |  صفحه {doc.page}"))
    canvas.drawRightString(A4[0] - 42, 24, label)
    canvas.restoreState()

SimpleDocTemplate(str(DOCS_DIR / "persian_guide.pdf"), pagesize=A4,
                  rightMargin=44, leftMargin=44, topMargin=42, bottomMargin=42,
                  title="راهنمای فارسی اجرای تحلیل‌گر موسیقی").build(story, onFirstPage=footer, onLaterPages=footer)
print(DOCS_DIR / "persian_guide.pdf")
