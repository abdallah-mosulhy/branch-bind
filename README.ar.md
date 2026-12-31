# Branch Bind

لو وكيل غيّر ترتيب معاملات دالة Python ووكيل تاني أضاف استدعاء للدالة في ملف مختلف، ممكن Git يدمج الملفين من غير تعارض وتوصل القيم لمعاملات غير المقصودة.

[جرّب المثال التفاعلي](https://abdallah-mosulhy.github.io/branch-bind/) · [حمّل الأداة](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch_bind.py) · [حمّل المهارة](https://github.com/abdallah-mosulhy/branch-bind/releases/latest/download/branch-bind-skill.zip) · [الدليل الكامل](README.md)

## تجربة سريعة

شغّل الملف باستخدام Python 3.11 أو أحدث. المثال يعمل محليًا بلا مكتبات إضافية.

```sh
python -I branch_bind.py --demo
python -I branch_bind.py --demo --handoff stock
```

في المثال تغيّر ترتيب المعاملين `amount` و`currency`. الاستدعاء الأول ما زال مقبولًا، لكن قيمة المبلغ تصل إلى معامل العملة. الاستدعاء الثاني يمرّر العملة مرتين فيُرفض. الاستدعاء الذي يحدّد اسم كل معامل يحافظ على التوزيع الصحيح.

## استخدام فروعك

استخدم نسخة حديثة من Git. حدّد نقطة انطلاق مشتركة وفرعين إلى ثمانية فروع محلية. استبدل أسماء المثال بأسماء فروعك. أضف `--root src` إذا كانت ملفات الحزم داخل مجلد src.

```sh
python -I branch_bind.py --base main --agent api=feature/api --agent client=feature/ui --json > report.json
python -I branch_bind.py --base main --agent api=feature/api --agent client=feature/ui --handoff client
```

افتح صفحة التجربة واضغط **Open JSON** واختر ملف التقرير. يمكنك تصفية النتائج حسب الوكيل وحفظ المراجعة. تتعامل الصفحة مع التقرير داخل المتصفح. قد تظهر أسماء الملفات والدوال ومعرّفات التعديلات، فراجع التقرير قبل مشاركته.

الأداة تقرأ التعديلات المسجّلة في Git فقط. بعض الاستدعاءات الديناميكية والتعديلات غير المسجّلة لن تظهر. راجع الفجوات وشغّل اختبارات التكامل قبل الدمج. راجع [الدليل الإنجليزي](README.md) للحدود وأكواد الخروج.
