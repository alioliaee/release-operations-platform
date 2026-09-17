# Operations Portal — Offline Demo Mode

این حالت برای تست UI/UX و flow منطقی پرتال بدون دسترسی به شبکه شرکت ساخته شده است.

## اجرا روی Windows

از root ریپو:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PORTAL_DEMO_RESET = "true"   # اختیاری؛ دیتای دمو را از نو می‌سازد
python -m uvicorn apps.operations_portal.demo:app --host 127.0.0.1 --port 8080 --workers 1
```

سپس:

```text
http://127.0.0.1:8080
```

کاربران دمو:

- `ali.demo`
- `sara.approver`
- `reza.ops`

رمز همه:

```text
demo1234
```

بعد از اولین اجرا برای حفظ History مقدار `PORTAL_DEMO_RESET` را پاک یا `false` کن.

## چه چیزهایی Mock هستند؟

در entrypoint دمو هیچ اتصال بیرونی لازم نیست:

- `xbank.cicd` و branch `config-setup`: in-memory repository provider
- GitLab branch/commit/Merge Request: شبیه‌سازی محلی
- Merge MR: صفحه محلی داخل خود Portal؛ پس از merge، source-of-truth دمو واقعاً تغییر می‌کند
- Release/build configuration outputs: داده‌های deterministic برای سناریوهای CLEAN / CHANGED / ADDED / MISSING
- ServiceStore Runtime Configuration: transport حافظه‌ای پشت همان `ServiceStoreClient` واقعی
- Git release history: repository و commitهای deterministic

Jira Bridge هنوز در محصول واقعی provider اجرایی ندارد؛ Demo فقط ticket-key discovery فعلی را با داده‌های deterministic تغذیه می‌کند و وانمود نمی‌کند integration پیاده‌نشده وجود دارد.

## Walkthrough پیشنهادی

### 1. Release Config Review

`مدیریت کانفیگ → بازبینی کانفیگ نسخه`

- Project: `xbank.coffer`
- Environment: `Production`
- Release: `3.14.0.0-demo`

باید اختلاف value، کلیدهای فقط CICD و فایل‌های فقط Release/CICD دیده شوند.

برای سناریوی clean از `xbank.coffer / Staging` استفاده کن.

### 2. Git-backed Config Change

`مدیریت کانفیگ → تغییر کانفیگ Git`

- `xbank.coffer / Production`
- فایل `appsettings.json`
- یک مقدار مثل `Cache.RedisTimeoutSeconds` را تغییر بده
- Preview بگیر
- MR بساز
- از لینک MR وارد GitLab شبیه‌سازی‌شده شو
- `Merge آزمایشی` را بزن
- به History برگرد

بعد از merge اگر دوباره همان فایل را باز کنی، مقدار جدید در source-of-truth دمو دیده می‌شود.

### 3. Runtime Configuration / Four-eyes

`مدیریت کانفیگ → کانفیگ Runtime`

- Platform: `Coffer`
- Environment: `Production`
- JSON را تغییر بده و Preview بگیر
- Request بساز
- با actor دیگری از switcher بالای صفحه وارد شو و Approve کن
- دوباره به requester برگرد و Apply کن

این flow از domain/workflow واقعی `ConfigurationApprovalWorkflow` استفاده می‌کند؛ فقط transport ServiceStore fake است.

### 4. Release Intelligence

`انتشار → هوشمندی انتشار`

repositoryهای دمو و commitهای deterministic نمایش داده می‌شوند، بدون نیاز به clone یا Git server.

## Production safety

Production entrypoint همچنان این است:

```powershell
python -m uvicorn apps.operations_portal.main:app ...
```

Demo entrypoint جداست:

```powershell
python -m uvicorn apps.operations_portal.demo:app ...
```

بنابراین Mockها از طریق import/entrypoint جدا فعال می‌شوند و برای Production لازم نیست flag یا کد مسیر اجرا را تغییر بدهی.
