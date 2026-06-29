from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import json
import os
from datetime import datetime
import qrcode
from io import BytesIO
import base64
import socket

app = Flask(__name__, static_folder='.')
CORS(app)

BASE_DIR = os.path.dirname(__file__)

# ---- 数据库适配：生产用PostgreSQL，本地用SQLite ----
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    import psycopg2
    import psycopg2.extras

    def get_db():
        conn = psycopg2.connect(DATABASE_URL)
        return conn

    def init_db():
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            CREATE TABLE IF NOT EXISTS responses (
                id SERIAL PRIMARY KEY,
                data TEXT NOT NULL,
                submit_time TEXT NOT NULL,
                ip_address TEXT
            )
        ''')
        conn.commit()
        cur.close()
        conn.close()

    PLACEHOLDER = '%s'
    LAST_INSERT = 'MAX(id)'
else:
    import sqlite3

    DB_PATH = os.path.join(BASE_DIR, 'responses.db')

    def get_db():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db():
        conn = get_db()
        conn.execute('''
            CREATE TABLE IF NOT EXISTS responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL,
                submit_time TEXT NOT NULL,
                ip_address TEXT
            )
        ''')
        conn.commit()
        conn.close()

    PLACEHOLDER = '?'
    LAST_INSERT = 'id'

init_db()

def fetch_all(rows):
    """Convert DB rows to dict list regardless of DB backend."""
    if DATABASE_URL:
        return [dict(r) for r in rows]
    return [dict(r) for r in rows]

# ==================== 问卷数据 ====================
QUESTIONS = [
    {"id": "q1", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "1. 您的性别：", "options": ["男", "女"]},
    {"id": "q2", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "2. 您的年龄：",
     "options": ["25岁及以下", "26-30岁", "31-35岁", "36-40岁", "41岁及以上"]},
    {"id": "q3", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "3. 您的学历：", "options": ["高中/中专及以下", "大专", "本科", "硕士及以上"]},
    {"id": "q4", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "4. 您的家庭月收入（税前）：",
     "options": ["5000元以下", "5001-10000元", "10001-20000元", "20001-30000元", "30000元以上"]},
    {"id": "q5", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "5. 您孩子目前就读的年级：", "options": ["小班", "中班", "大班", "混龄班"]},
    {"id": "q6", "part": "一、基本信息", "type": "radio", "required": True,
     "text": "6. 您是孩子的：", "options": ["父亲", "母亲", "（外）祖父母", "其他监护人"]},

    {"id": "q7", "part": "二、短视频使用习惯", "type": "radio", "required": True,
     "text": "7. 您平时刷短视频的频率是：",
     "options": ["几乎不刷（每周少于1次）", "偶尔刷（每周2-3次）", "经常刷（每天1-2次）", "几乎每天刷（每天3次及以上）"]},
    {"id": "q8", "part": "二、短视频使用习惯", "type": "radio", "required": True,
     "text": "8. 您每天平均刷短视频的总时长约为：",
     "options": ["30分钟以内", "30分钟-1小时", "1-2小时", "2-3小时", "3小时以上"]},
    {"id": "q9", "part": "二、短视频使用习惯", "type": "radio", "required": True,
     "text": "9. 您是否会主动搜索或关注育儿类短视频内容？",
     "options": ["从不主动搜索，刷到就看", "偶尔主动搜索", "经常主动搜索并关注相关账号", "专门关注大量育儿博主，将其作为主要育儿信息来源"]},
    {"id": "q10", "part": "二、短视频使用习惯", "type": "checkbox", "required": False,
     "text": "10. 您最常使用哪些平台获取育儿类短视频？（多选）",
     "options": ["抖音", "快手", "小红书", "微信视频号", "B站", "微博", "其他"]},

    {"id": "q11", "part": "三、短视频育儿内容接收与认知情况", "type": "checkbox", "required": False,
     "text": "11. 您关注的育儿短视频博主主要是什么类型？（多选）",
     "options": ["专业幼师/学前教育从业者", "育儿专家/儿童心理学家", "儿科医生/营养师", "普通家长的日常分享", "教育机构/育儿类自媒体", "明星/网红育儿分享", "其他"]},
    {"id": "q12", "part": "三、短视频育儿内容接收与认知情况", "type": "checkbox", "required": False,
     "text": "12. 您观看育儿短视频的主要目的是什么？（多选）",
     "options": ["获取育儿知识和实用方法", "解决当前育儿困惑/问题", "了解其他家庭的教育方式", "缓解育儿焦虑/寻求共鸣", "消遣娱乐，顺便看看", "获取教育产品/课程推荐", "其他"]},
    {"id": "q13", "part": "三、短视频育儿内容接收与认知情况", "type": "radio", "required": True,
     "text": "13. 对于短视频中不同的育儿观点和方法，您通常的做法是：",
     "options": ["直接照搬，觉得有用就试", "选择性参考，结合自己孩子情况调整", "仅浏览了解，不实际采纳", "会进一步查证或咨询专业人士后再决定", "不确定，视内容而定"]},
    {"id": "q14", "part": "三、短视频育儿内容接收与认知情况", "type": "radio", "required": True,
     "text": "14. 您对短视频平台上育儿内容整体质量的看法是：",
     "options": ["整体质量很高，专业可靠", "部分内容有用，但需要甄别", "良莠不齐，真假难辨", "整体质量较低，缺乏专业性", "没有明确判断"]},
    {"id": "q15", "part": "三、短视频育儿内容接收与认知情况", "type": "checkbox", "required": False,
     "text": "15. 您认为短视频育儿内容存在以下哪些问题？（多选）",
     "options": ["观点碎片化，不成体系", "夸大效果，危言耸听", "不同博主观点矛盾，让人困惑", "脱离实际，理想化/极端化", "隐含商业推广，不够客观", "制造焦虑，贩卖焦虑", "内容重复，同质化严重", "其他"]},

    {"id": "q16", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "16. 短视频让我学到了很多实用的育儿方法。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q17", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "17. 观看短视频后，我调整了自己对孩子的教育方式。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q18", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "18. 在习惯培养方面（如吃饭、睡觉、自理能力），短视频内容对我有帮助。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q19", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "19. 在情绪管理和亲子沟通方面，短视频内容给了我新的启发。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q20", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "20. 我会因为看到短视频中“别人家的孩子”而感到焦虑。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q21", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "21. 短视频中的育儿观点经常让我纠结“到底该听谁的”。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q22", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "22. 我曾尝试照搬短视频中的育儿方法，但效果不理想。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q23", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "23. 看完某些短视频后，我对自己目前的育儿方式产生过怀疑。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q24", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "24. 短视频让我更加重视孩子的早期教育和能力培养。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q25", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "25. 短视频内容让我更了解孩子在幼儿园的学习和生活。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q26", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "26. 参考短视频育儿内容后，我与孩子的亲子关系有所改善。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},
    {"id": "q27", "part": "四、短视频对育儿观念与行为的影响", "type": "likert", "required": True,
     "text": "27. 整体而言，短视频对我的育儿带来的积极影响大于消极影响。",
     "likert_labels": ["非常不同意", "不同意", "一般", "同意", "非常同意"]},

    {"id": "q28", "part": "五、育儿焦虑与困惑", "type": "checkbox", "required": False,
     "text": "28. 您是否曾因为短视频育儿内容而产生过以下感受？（多选）",
     "options": ["对比别人家孩子，觉得自己做得不够好", "担心错过孩子成长的关键期", "对某些育儿问题更加困惑（越看越迷茫）", "感觉自己的育儿方式“落伍了”", "被育儿产品的广告推销所吸引/困扰", "以上都没有"]},
    {"id": "q29", "part": "五、育儿焦虑与困惑", "type": "checkbox", "required": False,
     "text": "29. 如果您曾因短视频而产生育儿焦虑，主要原因是：（多选）",
     "options": ["短视频强化了“赢在起跑线”的观念", "看到其他家长“完美育儿”的分享", "反复推送同类型焦虑内容", "一些“专家”观点打破了我原有的育儿信念", "短视频中呈现的孩子发展标准和同龄人“平均水平”", "从未产生过焦虑", "其他"]},
    {"id": "q30", "part": "五、育儿焦虑与困惑", "type": "radio", "required": True,
     "text": "30. 感到困惑或焦虑时，您通常会：",
     "options": ["继续刷更多相关短视频寻找答案", "与家人朋友讨论", "咨询孩子的老师", "查阅专业书籍或权威网站", "顺其自然，不太在意", "其他"]},

    {"id": "q31", "part": "六、对幼儿园育儿引导的需求与期望", "type": "checkbox", "required": False,
     "text": "31. 您所在的幼儿园目前通过哪些方式提供育儿指导？（多选）",
     "options": ["家长会/家长开放日", "家园联系群（微信群/QQ群）", "育儿讲座/专家分享", "亲子活动", "家访/一对一沟通", "幼儿园公众号/视频号推送", "家长沙龙/读书会", "不清楚/没参加过", "其他"]},
    {"id": "q32", "part": "六、对幼儿园育儿引导的需求与期望", "type": "radio", "required": True,
     "text": "32. 您对幼儿园目前提供的育儿指导满意度如何？",
     "options": ["非常满意", "比较满意", "一般", "不太满意", "非常不满意"]},
    {"id": "q33", "part": "六、对幼儿园育儿引导的需求与期望", "type": "radio", "required": True,
     "text": "33. 面对繁杂的短视频育儿内容，您是否希望幼儿园提供帮助？",
     "options": ["非常希望", "比较希望", "无所谓", "不太希望", "完全不希望"]},
    {"id": "q34", "part": "六、对幼儿园育儿引导的需求与期望", "type": "checkbox", "required": False,
     "text": "34. 您最希望幼儿园在哪些方面为您提供育儿引导？（多选，限选3项）",
     "options": ["甄别短视频育儿内容的真伪和科学性", "提供系统化、分年龄段的育儿知识", "针对孩子个体问题的具体指导", "幼儿情绪管理与社交能力培养", "幼小衔接准备", "亲子沟通技巧", "儿童行为习惯养成", "其他"]},
    {"id": "q35", "part": "六、对幼儿园育儿引导的需求与期望", "type": "checkbox", "required": False,
     "text": "35. 您更能接受幼儿园以下哪些形式的育儿引导？（多选）",
     "options": ["短视频/直播科普（幼儿园自制育儿短视频）", "图文推送（公众号文章/图片卡片）", "线下育儿讲座/专家分享", "一对一家长约谈", "家长沙龙/座谈会（家长们互相交流）", "亲子活动中的即时指导", "推荐优质育儿书单/资源", "其他"]},
    {"id": "q36", "part": "六、对幼儿园育儿引导的需求与期望", "type": "textarea", "required": False,
     "text": "36. 对于幼儿园帮助家长树立科学育儿观念、合理利用短视频资源，您有什么具体的建议？"},
]

# ==================== API路由 ====================

@app.route('/api/questions')
def api_questions():
    return jsonify(QUESTIONS)

@app.route('/api/submit', methods=['POST'])
def submit():
    try:
        data = request.json
        answers = data.get('answers', {})
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            f'INSERT INTO responses (data, submit_time, ip_address) VALUES ({PLACEHOLDER}, {PLACEHOLDER}, {PLACEHOLDER})',
            [json.dumps(answers, ensure_ascii=False), datetime.now().strftime('%Y-%m-%d %H:%M:%S'), request.remote_addr]
        )
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/responses')
def get_responses():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM responses ORDER BY id DESC')
    rows = fetch_all(cur.fetchall())
    cur.close()
    conn.close()
    result = []
    for row in rows:
        result.append({
            'id': row['id'],
            'parsed': json.loads(row['data']),
            'submit_time': row['submit_time'],
            'ip_address': row['ip_address']
        })
    return jsonify({'responses': result})

@app.route('/api/response/<int:rid>', methods=['DELETE'])
def delete_response(rid):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('DELETE FROM responses WHERE id = %s' if DATABASE_URL else 'DELETE FROM responses WHERE id = ?', [rid])
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/qrcode')
def get_qrcode():
    # On production, use the actual domain
    base_url = os.environ.get('PUBLIC_URL', f'http://{get_local_ip()}:5000')
    qr = qrcode.QRCode(box_size=6, border=2)
    qr.add_data(base_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='#333', back_color='white')
    buf = BytesIO()
    img.save(buf, format='PNG')
    b64 = base64.b64encode(buf.getvalue()).decode()
    return jsonify({'qrcode': f'data:image/png;base64,{b64}', 'url': base_url})

@app.route('/api/export/csv')
def export_csv():
    import csv
    import io
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM responses ORDER BY id ASC')
    rows = fetch_all(cur.fetchall())
    cur.close()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    headers = ['提交时间', 'IP地址']
    for q in QUESTIONS:
        headers.append(q['text'])
    writer.writerow(headers)

    for row in rows:
        data = json.loads(row['data'])
        line = [row['submit_time'], row['ip_address']]
        for q in QUESTIONS:
            val = data.get(q['id'], '')
            if isinstance(val, list):
                line.append('; '.join(val))
            else:
                line.append(val or '')
        writer.writerow(line)

    output.seek(0)
    return output.getvalue(), 200, {
        'Content-Type': 'text/csv; charset=utf-8-sig',
        'Content-Disposition': 'attachment; filename=survey_responses.csv'
    }

@app.route('/api/stats')
def stats():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) as c FROM responses')
    total = cur.fetchone()
    cur.execute(
        "SELECT COUNT(*) as c FROM responses WHERE submit_time LIKE %s" if DATABASE_URL else
        "SELECT COUNT(*) as c FROM responses WHERE submit_time LIKE ?",
        [datetime.now().strftime('%Y-%m-%d') + '%']
    )
    today = cur.fetchone()
    cur.close()
    conn.close()
    if DATABASE_URL:
        total = total[0]
        today = today[0]
    else:
        total = total['c']
        today = today['c']
    return jsonify({'total': total, 'today': today})

@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'survey.html')

@app.route('/admin')
def admin():
    return send_from_directory(BASE_DIR, 'admin.html')

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return '127.0.0.1'

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print('=' * 55)
    print('  Survey questionnaire system started!')
    if DATABASE_URL:
        print(f'  Mode:    Production (PostgreSQL)')
    else:
        print(f'  Mode:    Development (SQLite)')
    print(f'  Web:     http://localhost:{port}')
    print(f'  Admin:   http://localhost:{port}/admin')
    print('=' * 55)
    import sys
    sys.stdout.flush()
    app.run(host='0.0.0.0', port=port, debug=False)
