import subprocess
import re
import argparse
import urllib.request
import urllib.error
import json
import ssl
from datetime import datetime

JIRA_BASE_URL = "https://jira.dotin.ir/rest/api/2/issue"
JIRA_BROWSE_URL = "https://jira.dotin.ir/browse"

try:
    ssl._create_default_https_context = ssl._create_unverified_context
except AttributeError:
    pass

def get_git_commits(last_tag, current_tag, fallback_limit):
    try:
        cmd = ["git", "log", f"{last_tag}..{current_tag}", "--oneline", "--no-merges"]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', check=True)
        return result.stdout.splitlines()
    except subprocess.CalledProcessError:
        print(f"⚠️ Tag '{last_tag}' not found. Fetching the last {fallback_limit} commits up to '{current_tag}'...")
        try:
            cmd = ["git", "log", current_tag, f"-n", str(fallback_limit), "--oneline", "--no-merges"]
            result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', check=True)
            return result.stdout.splitlines()
        except Exception as e:
            print(f"❌ Error fetching fallback commits: {e}")
            return []

def extract_ticket_data(commits):
    jira_pattern = re.compile(r"WEPOD-\d+", re.IGNORECASE)
    pr_pattern = re.compile(r"Pull request #(\d+)", re.IGNORECASE)
    
    ticket_map = {}
    
    for commit in commits:
        pr_match = pr_pattern.search(commit)
        pr_num = int(pr_match.group(1)) if pr_match else 0
        
        tickets = jira_pattern.findall(commit)
        for t in set(tickets):
            t_upper = t.upper()
            if t_upper not in ticket_map:
                ticket_map[t_upper] = pr_num
            else:
                if pr_num > ticket_map[t_upper]:
                    ticket_map[t_upper] = pr_num
                    
    return ticket_map

def format_time(seconds):
    if not seconds: return "0 دقیقه"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    parts = []
    if hours > 0: parts.append(f"{hours} ساعت")
    if minutes > 0: parts.append(f"{minutes} دقیقه")
    return " و ".join(parts) if parts else "0 دقیقه"

def fetch_jira_details(ticket, pr_num, auth_token):
    url = f"{JIRA_BASE_URL}/{ticket}"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Basic {auth_token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
            f = data.get('fields', {})
            
            time_spent_seconds = f.get('timespent') or 0
            
            return {
                'ticket': ticket,
                'pr_number': pr_num,
                'summary': f.get('summary', 'بدون عنوان'),
                'type': f.get('issuetype', {}).get('name', 'Task'),
                'status': f.get('status', {}).get('name', 'Unknown'),
                'assignee': f.get('assignee', {}).get('displayName', 'نامشخص') if f.get('assignee') else 'نامشخص',
                'time_spent_seconds': time_spent_seconds,
                'time_spent_text': format_time(time_spent_seconds)
            }
    except Exception as e:
        print(f"⚠️ Error fetching {ticket}: {e}")
        return None

def generate_html(current_tag, last_tag, categories, top_task, output_file):
    date_str = datetime.now().strftime("%Y-%m-%d | %H:%M")
    
    css_styles = """
    :root {
        --primary: #10b981;          /* سبز اصلی زمردی */
        --primary-dark: #059669;     /* سبز تیره برای هاورها */
        --primary-light: #ecfdf5;    /* سبز بسیار ملایم پس‌زمینه */
        --bg-color: #f8fafc;
        --card-bg: #ffffff;
        --text-main: #0f172a;
        --text-muted: #64748b;
        --border-color: #e2e8f0;
    }
    
    * { box-sizing: border-box; margin: 0; padding: 0; }
    
    body { 
        font-family: 'Vazirmatn', -apple-system, BlinkMacSystemFont, Tahoma, sans-serif !important; 
        background: var(--bg-color); 
        color: var(--text-main); 
        line-height: 1.7; 
        padding-bottom: 60px; 
    }
    
    @keyframes slideUp { 0% { opacity: 0; transform: translateY(25px); } 100% { opacity: 1; transform: translateY(0); } }
    @keyframes fadeIn { 0% { opacity: 0; } 100% { opacity: 1; } }
    @keyframes gradientBG { 0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } 100% { background-position: 0% 50%; } }
    @keyframes pulseTag { 0% { box-shadow: 0 0 0 0 rgba(255,255,255, 0.4); } 70% { box-shadow: 0 0 0 10px rgba(255,255,255, 0); } 100% { box-shadow: 0 0 0 0 rgba(255,255,255, 0); } }

    .container { max-width: 920px; margin: 40px auto; background: var(--card-bg); border-radius: 24px; box-shadow: 0 20px 50px rgba(15, 23, 42, 0.04); overflow: hidden; animation: slideUp 0.6s cubic-bezier(0.16, 1, 0.3, 1); }
    
    /* هدر با تم سبز و سفید و افکت شیشه‌ای داینامیک */
    .header { 
        background: linear-gradient(-45deg, #047857, #10b981, #065f46, #14b8a6); 
        background-size: 400% 400%; 
        animation: gradientBG 12s ease infinite; 
        color: white; 
        padding: 65px 40px; 
        text-align: center; 
        position: relative; 
    }
    .header h1 { font-size: 34px; font-weight: 900; margin-bottom: 15px; text-shadow: 0 2px 10px rgba(0,0,0,0.15); letter-spacing: -0.5px; }
    .version-tag { display: inline-block; background: rgba(255, 255, 255, 0.18); backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px); padding: 8px 26px; border-radius: 50px; font-size: 17px; font-weight: 800; border: 1px solid rgba(255,255,255,0.35); animation: pulseTag 2.5s infinite; margin-bottom: 18px; }
    .header .meta { font-size: 14px; opacity: 0.85; font-weight: 400; }

    .content { padding: 40px; }
    
    /* باکس طلایی شیشه‌ای ارتقا یافته */
    .top-task-card {
        display: flex; align-items: center; gap: 22px; 
        background: rgba(254, 243, 199, 0.4); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
        border: 1.5px solid #f59e0b; border-radius: 20px; padding: 24px; margin-bottom: 35px;
        box-shadow: 0 12px 30px rgba(245, 158, 11, 0.08); animation: slideUp 0.7s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .top-task-icon { font-size: 48px; filter: drop-shadow(0 4px 8px rgba(245,158,11,0.3)); }
    .top-task-info h3 { font-size: 17px; color: #b45309; margin-bottom: 6px; font-weight: 800; }
    .top-task-info p { font-size: 16px; font-weight: 700; color: #78350f; margin-bottom: 12px; line-height: 1.6; }
    .top-task-time { display: inline-flex; align-items: center; gap: 6px; background: #f59e0b; color: white; padding: 6px 14px; border-radius: 50px; font-size: 13px; font-weight: 800; }
    
    /* استایل بخش فیلتر پیشرفته */
    .filter-wrapper { margin-bottom: 30px; background: #f1f5f9; padding: 6px; border-radius: 14px; display: inline-flex; gap: 6px; flex-wrap: wrap; }
    .filter-btn { border: none; background: transparent; color: var(--text-muted); padding: 8px 18px; font-family: inherit; font-size: 14px; font-weight: 700; border-radius: 10px; cursor: pointer; transition: all 0.25s ease; }
    .filter-btn:hover { color: var(--text-main); background: rgba(255,255,255,0.5); }
    .filter-btn.active { background: var(--card-bg); color: var(--primary-dark); box-shadow: 0 4px 10px rgba(0,0,0,0.04); }

    .category-section { margin-bottom: 45px; }
    .category-title { font-size: 20px; font-weight: 850; color: var(--text-main); margin-bottom: 22px; display: flex; align-items: center; gap: 10px; border-bottom: 2px dashed var(--border-color); padding-bottom: 12px; }

    /* کارت‌های جدید روتوش شده با هاور روان و افکت انتقال سه بعدی ریز */
    .task-card { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 18px; padding: 24px; margin-bottom: 18px; transition: transform 0.3s cubic-bezier(0.25, 1, 0.5, 1), box-shadow 0.3s ease, border-color 0.3s ease; position: relative; border-right: 4px solid var(--border-color); display: block; }
    .task-card:hover { transform: translateY(-4px); box-shadow: 0 16px 32px rgba(16, 185, 129, 0.05); border-color: #cbd5e1; border-right-color: var(--primary); }
    
    /* استایل‌های وضعیت انیمیشن فیلتر */
    .task-card.hidden { display: none !important; }
    .task-card.fade-in { animation: fadeIn 0.4s ease forwards; }

    .task-header { display: flex; align-items: flex-start; gap: 14px; margin-bottom: 16px; flex-wrap: wrap; }
    .jira-id { background: var(--primary-light); color: var(--primary-dark); padding: 6px 14px; border-radius: 10px; font-weight: 800; text-decoration: none; font-size: 13.5px; white-space: nowrap; transition: background 0.2s; border: 1px solid rgba(16,185,129,0.15); }
    .jira-id:hover { background: #d1fae5; }
    
    .pr-badge { background: #f1f5f9; color: #475569; padding: 6px 14px; border-radius: 10px; font-size: 13px; font-weight: 700; border: 1px solid #e2e8f0; white-space: nowrap; }
    .pr-badge svg { display: inline-block; vertical-align: middle; margin-left: 4px; }
    
    .task-text { font-size: 16px; font-weight: 600; color: var(--text-main); line-height: 1.6; margin-top: 2px; flex-basis: 100%; }
    
    .task-footer { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; border-top: 1px solid #f1f5f9; padding-top: 16px; }
    .badge { display: flex; align-items: center; gap: 6px; padding: 6px 14px; border-radius: 50px; font-size: 13px; font-weight: 600; }
    .badge-user { background: #f8fafc; color: #475569; border: 1px solid #e2e8f0; }
    
    /* پالت رنگی وضعیت‌ها هماهنگ با تم سبز/سفید/مینیمال */
    .status-done { background: #d1fae5; color: #065f46; }       /* سبز ملایم */
    .status-test { background: #fef3c7; color: #92400e; }       /* زرد ملایم */
    .status-prog { background: #e0f2fe; color: #0369a1; }       /* آبی ملایم */
    .status-def { background: #f1f5f9; color: #334155; }        /* خاکستری ملایم */
    
    .time-badge-small { background: #fff9db; color: #854d0e; padding: 6px 14px; border-radius: 10px; font-size: 13px; font-weight: 700; border: 1px solid #ffe066; }
    .empty-state { text-align: center; color: var(--text-muted); font-size: 16px; padding: 30px; border: 2px dashed var(--border-color); border-radius: 16px; }
    """

    html = f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>مستندات انتشار | {current_tag}</title>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/vazirmatn@33.0.0/Vazirmatn-font-face.css" />
    <style>{css_styles}</style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div class="version-tag">🚀 نسخه {current_tag}</div>
            <h1>گزارش تغییرات و امکانات جدید</h1>
            <div class="meta">بر اساس تغییرات از نسخه {last_tag} • تاریخ استخراج: {date_str}</div>
        </div>
        <div class="content">"""

    has_any_tasks = any(len(tasks) > 0 for tasks in categories.values())
    
    if not has_any_tasks:
        html += "<div class='empty-state'>هیچ تیکت جیرایی در کامیت‌های این نسخه (یا در ارتباط با کامیت‌ها) یافت نشد.</div>"
    else:
        # ۱. استخراج تمام وضعیت‌های متمایز موجود در این ریلیز به صورت پویا جهت ساخت دکمه‌های فیلتر
        all_statuses = set()
        for cat, tasks in categories.items():
            for t in tasks:
                all_statuses.add(t['status'])
        
        # ساخت باکس فیلتر وضعیت‌ها بصورت کاملا هوشمند و پویا
        html += '<div class="filter-wrapper">'
        html += '<button class="filter-btn active" onclick="filterStatus(\'ALL\')">همه وضعیت‌ها</button>'
        for status in sorted(all_statuses):
            html += f'<button class="filter-btn" onclick="filterStatus(\'{status}\')">{status}</button>'
        html += '</div>'

        # نمایش باکس طلایی شیشه‌ای سنگین‌ترین تسک
        if top_task and top_task['time_spent_seconds'] > 0:
            html += f"""
            <div class="top-task-card">
                <div class="top-task-icon">🏆</div>
                <div class="top-task-info">
                    <h3>سنگین‌ترین تسک این نسخه</h3>
                    <p><a href="{JIRA_BROWSE_URL}/{top_task['ticket']}" style="color: inherit; text-decoration: none;" target="_blank">{top_task['ticket']}</a> - {top_task['summary']}</p>
                    <div class="top-task-time">
                        <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"></circle><path stroke-linecap="round" stroke-linejoin="round" d="M12 6v6l4 2"></path></svg>
                        زمان صرف شده: {top_task['time_spent_text']}
                    </div>
                </div>
            </div>
            """

        delay = 0.1
        for cat, tasks in categories.items():
            if not tasks: continue
            
            # بخش‌ها هم ویژگی دیتا فیلتر اختصاصی دارند تا اگر در فیلتری کاملا خالی شدند کل بخش مخفی شود
            html += f"<div class='category-section' data-category-block style='animation-delay: {delay}s; animation: slideUp 0.5s ease-out backwards;'>"
            html += f"<div class='category-title'>{cat}</div>"
            
            for t in tasks:
                status_lower = t['status'].lower()
                if status_lower in ['done', 'closed', 'resolved', 'تکمیل شده']:
                    status_class = 'status-done'
                elif 'test' in status_lower or 'review' in status_lower:
                    status_class = 'status-test'
                elif 'progress' in status_lower or 'doing' in status_lower:
                    status_class = 'status-prog'
                else:
                    status_class = 'status-def'

                pr_html = ""
                if t.get('pr_number', 0) > 0:
                    pr_html = f"""<div class="pr-badge"><svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 7v8a2 2 0 002 2h6M8 7V5a2 2 0 012-2h4.586a1 1 0 01.707.293l4.414 4.414a1 1 0 01.293.707V15a2 2 0 01-2 2h-2M8 7H6a2 2 0 00-2 2v10a2 2 0 002 2h8a2 2 0 002-2v-2"></path></svg> PR #{t['pr_number']}</div>"""
                
                time_html = ""
                if t['time_spent_seconds'] > 0:
                    time_html = f"""<div class="time-badge-small">⏱️ {t['time_spent_text']}</div>"""

                # اضافه کردن اتریبیوت data-status جهت فیلترینگ با جاوااسکریپت روی کارت‌ها
                html += f"""
                <div class="task-card" data-status="{t['status']}">
                    <div class="task-header">
                        <a href="{JIRA_BROWSE_URL}/{t['ticket']}" class="jira-id" target="_blank">{t['ticket']}</a>
                        {pr_html}
                        {time_html}
                        <div class="task-text">{t['summary']}</div>
                    </div>
                    <div class="task-footer">
                        <span class="badge badge-user">
                            <svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24"><path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/></svg>
                            {t['assignee']}
                        </span>
                        <span class="badge {status_class}">
                            <svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/></svg>
                            وضعیت: {t['status']}
                        </span>
                    </div>
                </div>"""
            
            html += "</div>"
            delay += 0.1
    
    # کد جاوااسکریپت داینامیک برای فیلتر کردن کارت‌ها و مدیریت فعال بودن دکمه‌ها
    html += """
        </div>
    </div>
    
    <script>
    function filterStatus(status) {
        // ۱. مدیریت وضعیت دکمه فعال
        const buttons = document.querySelectorAll('.filter-btn');
        buttons.forEach(btn => btn.classList.remove('active'));
        event.target.classList.add('active');
        
        // ۲. فیلتر کردن کارت‌ها به همراه انیمیشن نرم
        const cards = document.querySelectorAll('.task-card');
        cards.forEach(card => {
            card.classList.remove('fade-in');
            if (status === 'ALL' || card.getAttribute('data-status') === status) {
                card.classList.remove('hidden');
                card.classList.add('fade-in');
            } else {
                card.classList.add('hidden');
            }
        });
        
        // ۳. مخفی کردن بخش‌های دسته‌بندی اگر هیچ کارت فعالی در آن‌ها وجود ندارد
        const sections = document.querySelectorAll('.category-section');
        sections.forEach(sec => {
            const visibleCards = sec.querySelectorAll('.task-card:not(.hidden)');
            if (visibleCards.length === 0) {
                sec.style.display = 'none';
            } else {
                sec.style.display = 'block';
            }
        });
    }
    </script>
</body>
</html>"""

    with open(output_file, "w", encoding="utf-8") as f: 
        f.write(html)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--last-tag', required=True)
    parser.add_argument('--current-tag', default="HEAD")
    parser.add_argument('--output', default="ReleaseNotes.html")
    parser.add_argument('--jira-auth', required=True)
    parser.add_argument('--fallback-limit', type=int, default=50)
    
    args = parser.parse_args()
    
    commits = get_git_commits(args.last_tag, args.current_tag, args.fallback_limit)
    print(f"📦 Found {len(commits)} commits to process.")
    
    ticket_map = extract_ticket_data(commits)
    print(f"🎫 Extracted {len(ticket_map)} unique Jira tickets.")
    
    jira_data = []
    if args.jira_auth != "****":
        for ticket_id, pr_num in ticket_map.items():
            res = fetch_jira_details(ticket_id, pr_num, args.jira_auth)
            if res: jira_data.append(res)
            
    jira_data.sort(key=lambda x: x.get('pr_number', 0), reverse=True)
    
    top_task = None
    if jira_data:
        top_task = max(jira_data, key=lambda x: x.get('time_spent_seconds', 0))
            
    categories = {
        "🌟 ویژگی‌های جدید (Stories/Features)": [x for x in jira_data if x['type'].lower() in ['story', 'feature', 'epic']],
        "🐛 رفع باگ‌ها (Bug Fixes)": [x for x in jira_data if x['type'].lower() in ['bug', 'hotfix', 'defect']],
        "⚙️ تسک‌های فنی و بهبودها": [x for x in jira_data if x['type'].lower() not in ['story', 'feature', 'epic', 'bug', 'hotfix', 'defect']]
    }
    
    generate_html(args.current_tag, args.last_tag, categories, top_task, args.output)
    print("✅ Release Notes generated successfully with Mint/Emerald UI, dynamic filters and smooth animations!")

if __name__ == "__main__":
    main()
