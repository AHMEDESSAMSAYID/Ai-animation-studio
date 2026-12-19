# دليل التثبيت — MA Ocean Animation Studio

## المتطلبات
- حساب Claude يدعم الإضافات (Claude Code عبر الطرفية أو تطبيق Claude Desktop – تبويب Code، أو claude.ai / Cowork).
- **Python 3.10 أو أحدث** على الجهاز الذي يعمل عليه Claude Code.
  - ويندوز: ثبّت Python من python.org وفعّل خيار «Add Python to PATH». إذا لم يعمل الأمر `python3` استخدم `py -3`.
  - ماك: `python3 --version` (ثبّته من python.org إن لم يكن موجوداً).
- **FFmpeg** (مستحسن): مطلوب لفحص الفيديو والصوت تقنياً وللتحقق من ملف التصدير النهائي. بدونه لا يمكن اعتماد التصدير.
  - ويندوز: `winget install Gyan.FFmpeg` — ماك: `brew install ffmpeg`.
- **تطبيق Claude Desktop** على جهاز كل موظف، و**Claude in Chrome** (إضافة كروم) مسجّلة بنفس حساب Claude ومفعّلة من
  Settings ← Connectors. متاحة للاشتراكات المدفوعة (Pro / Max / Team / Enterprise). رابط الإضافة:
  https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn
  في Claude Code: شغّل `claude --chrome` أو اكتب `/chrome` واختر Enabled by default.
- **Git** (فقط إذا كان الفريق في أماكن مختلفة ويستخدم المزامنة عبر GitHub): ويندوز `winget install Git.Git`
  (يتضمن Git LFS للصور والفيديو) — ماك: `brew install git git-lfs`. وحساب GitHub لكل موظف.
- **مجلد مشترك** للفريق (مساحة العمل) خارج مجلد الإضافة وخارج Git، مثل مجلد على خادم الملفات أو قرص شبكي.

## التثبيت
### Claude Code (الطرفية أو تطبيق Desktop)
اكتب داخل Claude:
```
/plugin install ma-ocean-animation-studio --marketplace AHMEDESSAMSAYID/ai-enimation-studio
```
أو على خطوتين:
```
/plugin marketplace add AHMEDESSAMSAYID/ai-enimation-studio
/plugin install ma-ocean-animation-studio@ma-ocean-studio
```
في تطبيق Desktop: تبويب Code ← زر **+** ← **Add plugins**.

### claude.ai / Cowork
**Customize ← Plugins ← Add ← Add marketplace** ثم أدخل `AHMEDESSAMSAYID/ai-enimation-studio`.
المستودع خاص، لذلك يجب ربط **Claude GitHub App** بالحساب الذي يملك صلاحية القراءة.
ملاحظة: تشغيل محرك الإضافة يحتاج بيئة فيها Python وصلاحية الوصول إلى المجلد المشترك؛ تحقق من ذلك قبل الاعتماد على Cowork.

### للتجربة المحلية (للمطورين)
```
claude --plugin-dir /المسار/إلى/المستودع
```

## التحقق بعد التثبيت
1. اكتب في Claude: «ما الوضع الحالي للاستوديو؟». يجب أن يطلب منك مسار المجلد المشترك واسمك.
2. أول مرة فقط (المسؤول): يطلب Claude إنشاء مساحة العمل ثم يفحص التخزين (كتابة، قراءة، إعادة تسمية ذرية، قفل).
3. يضيف المسؤول زميله باسمه وصلاحياته (منتج، معتمِد، مخوَّل بالإنفاق).
4. على جهاز الزميل: يثبّت الإضافة ويخبر Claude بمسار المجلد نفسه واسمه كما سُجّل.

## التحديث
`/plugin update ma-ocean-animation-studio` (أو من واجهة الإضافات). بيانات الإنتاج في المجلد المشترك لا تتأثر بالتحديث.
إعدادات الجهاز المحلية (المسار والاسم) محفوظة في مجلد بيانات الإضافة `${CLAUDE_PLUGIN_DATA}`.

## الأمان
- لا تضع مفاتيح API أو كلمات مرور في المجلد المشترك أو في Git.
- لا تخزّن ملفات الوسائط الكبيرة في المستودع؛ مكانها المجلد المشترك.
- خذ نسخة احتياطية يومية: قل لـ Claude «خذ نسخة احتياطية».
