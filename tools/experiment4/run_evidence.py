from __future__ import annotations

import argparse
import json
import os
import re
import sys
import secrets
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CURRENT = ROOT / '核心' / '01-校园快递驿站包裹管理系统'
sys.path.insert(0, str(CURRENT / '.venv' / 'Lib' / 'site-packages'))
from dotenv import load_dotenv
load_dotenv(CURRENT / '.env')

parser = argparse.ArgumentParser()
parser.add_argument('--project', required=True)
parser.add_argument('--database', required=True)
parser.add_argument('--phase', required=True)
parser.add_argument('--initialize', action='store_true')
parser.add_argument('--serve', type=int)
args = parser.parse_args()
project = Path(args.project).resolve()
assert args.database.startswith('courier_exp4_') and args.database.replace('_', '').isalnum()
os.environ['DB_NAME'] = args.database
os.environ['DJANGO_SETTINGS_MODULE'] = 'courier_web.settings'
os.environ['AUTH_DB_PATH'] = str(ROOT / 'exp4_work' / 'auth_test.sqlite3')
sys.path.insert(0, str(project))
os.chdir(project)
import django
django.setup()
from django.test import Client
from django.core.management import call_command
from station import db

out = ROOT / 'exp4_work' / 'evidence' / args.phase
out.mkdir(parents=True, exist_ok=True)

if args.initialize:
    with db.connection(include_database=False) as conn, conn.cursor() as cur:
        cur.execute('SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', [args.database])
        if cur.fetchone():
            raise RuntimeError('Test database already exists; choose a fresh name.')
        for filename in ['01_schema.sql', '02_programmability.sql', '03_seed_and_verification.sql']:
            content = (project / 'sql' / filename).read_text(encoding='utf-8-sig')
            content = content.replace('courierservice', args.database)
            # The initial loader misreads delimiters inside block comments.
            # Test setup removes comments to run the unchanged initial SQL via MySQL.
            content = re.sub(r'/\*.*?\*/', '', content, flags=re.S)
            content = re.sub(r'^\s*--.*$', '', content, flags=re.M)
            if filename == '03_seed_and_verification.sql':
                content = content.split('DROP PROCEDURE IF EXISTS sp_seed_demo_packages')[0]
                # Remove an incomplete trailing DELIMITER change before demo data.
                content = content.rsplit('DELIMITER', 1)[0] if content.rstrip().endswith('DELIMITER $$') else content
            for statement in db.split_sql_script(content):
                cur.execute(statement)
                while cur.nextset():
                    pass
        cur.execute('SELECT EVENT_NAME FROM information_schema.EVENTS WHERE EVENT_SCHEMA=%s', [args.database])
        for item in cur.fetchall():
            cur.execute(f'ALTER EVENT `{args.database}`.`{item["EVENT_NAME"]}` DISABLE')
    print('Initialized isolated database:', args.database)

if args.serve:
    call_command('runserver', f'127.0.0.1:{args.serve}', use_reloader=False)
    raise SystemExit

client = Client()
records = []
from django.conf import settings
has_auth = 'django.contrib.auth' in settings.INSTALLED_APPS
credentials = ROOT / 'exp4_work' / '.demo_credentials.json'
if has_auth:
    from django.contrib.auth import get_user_model
    call_command('migrate', verbosity=0, interactive=False)
    if credentials.exists():
        auth_data = json.loads(credentials.read_text(encoding='utf-8'))
    else:
        auth_data = {'username': 'exp4reviewer', 'password': secrets.token_urlsafe(18)}
        credentials.write_text(json.dumps(auth_data), encoding='utf-8')
    user, _ = get_user_model().objects.get_or_create(username=auth_data['username'])
    user.first_name = '实验4测试员'
    user.is_active = user.is_staff = True
    user.set_password(auth_data['password'])
    user.save()
    client.login(**auth_data)

def counters():
    return db.fetch_one('SELECT (SELECT COUNT(*) FROM packages) AS packages, (SELECT COUNT(*) FROM pickup_record) AS pickups, (SELECT COALESCE(SUM(current_quantity),0) FROM shelf_location) AS occupancy, (SELECT COUNT(*) FROM notification) AS notices')

def record(case, name, expected, observed, passed, response=None):
    item = {'id': case, 'name': name, 'expected': expected, 'observed': observed, 'passed': bool(passed)}
    records.append(item)
    if response is not None:
        (out / f'{case}.html').write_bytes(response.content)
    print(case, 'PASS' if passed else 'FAIL', observed)

def inbound(tracking, name='测试收件人', phone='13800001001'):
    return client.post('/inbound/', {'tracking_no': tracking, 'recipient_name': name, 'recipient_phone': phone, 'operator_name': '实验4测试员'})

def pickup(code, **extra):
    form = {'pickup_code': code, 'verification_type': 'PICKUP_CODE', 'verified_recipient_identity': '1', 'operator_name': '实验4测试员'}
    form.update(extra)
    return client.post('/pickup/', form)

call_command('check')
runtime = {'python': sys.version.split()[0], 'django': django.get_version(), 'mysql': db.fetch_one('SELECT VERSION() AS version')['version'], 'database': args.database, 'run_at': datetime.now().isoformat(timespec='seconds'), 'project': str(project)}

resp = client.get('/inbound/')
record('T01', '空数据页面', 'HTTP 200，暂无入库记录', {'http': resp.status_code, 'empty_message': '暂无入库记录' in resp.content.decode()}, resp.status_code == 200 and '暂无入库记录' in resp.content.decode(), resp)

before = counters()
resp = inbound('SFEXP420261008001')
p1 = db.fetch_one('SELECT package_id,pickup_code,shelf_id,status FROM packages WHERE tracking_no=%s', ['SFEXP420261008001'])
after = counters()
record('T02', '正常入库', '增加1个包裹、1个库位占用和待发送通知', {'http':resp.status_code, 'before':before,'after':after,'result':p1}, p1 and p1['status']=='IN_STOCK' and after['occupancy']==before['occupancy']+1 and after['notices']>before['notices'], resp)

before=counters(); resp=inbound('SFEXP420261008001'); after=counters()
record('T03','重复运单','拒绝入库，计数不变',{'unchanged':before==after,'http':resp.status_code},before==after and ('Duplicate' in resp.content.decode() or '已存在' in resp.content.decode() or '重复' in resp.content.decode()),resp)

before=counters(); resp=inbound('SFEXP420261008002',phone='123456'); after=counters()
record('T04','无效手机号','拒绝保存，计数不变',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

before=counters(); resp=inbound('SFEXP420261008003',name=''); after=counters()
record('T05','绕过浏览器提交空姓名','服务端拒绝保存',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

before=counters(); resp=pickup(p1['pickup_code'],verified_recipient_identity='0'); after=counters()
record('T06','本人身份未确认','拒绝出库，状态和占用不变',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

before=counters(); resp=pickup(p1['pickup_code'],is_proxy='1',proxy_name='代取测试员',verified_proxy_identity='1'); after=counters()
record('T07','代取资料缺失','拒绝出库，状态和占用不变',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

before=counters(); resp=pickup('A-99-99-9999'); after=counters()
record('T08','不存在的取件码','显示取件码不存在，计数不变',{'unchanged':before==after,'http':resp.status_code},before==after and '取件码不存在' in resp.content.decode(),resp)

inbound('SFEXP420261008004')
p2=db.fetch_one('SELECT package_id,pickup_code FROM packages WHERE tracking_no=%s',['SFEXP420261008004'])
before=counters(); resp=pickup(p2['pickup_code'],actual_user_phone='13800138002'); after=counters()
record('T09','其他已登记用户手机号本人取件','拒绝出库，不改变包裹状态',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

before=counters(); resp=pickup(p1['pickup_code'],actual_user_phone='13800001001'); after=counters()
state=db.fetch_one('SELECT status,outbound_time FROM packages WHERE package_id=%s',[p1['package_id']])
record('T10','正常本人取件','保存1条取件记录，已取件，释放1个占用',{'before':before,'after':after,'state':state},state['status']=='PICKED_UP' and after['pickups']==before['pickups']+1 and after['occupancy']==before['occupancy']-1,resp)

before=counters(); resp=pickup(p1['pickup_code']); after=counters()
record('T11','重复取件','拒绝重复出库，不增加取件记录',{'unchanged':before==after,'http':resp.status_code},before==after,resp)

saved_database=os.environ['DB_NAME']; os.environ['DB_NAME']=args.database+'_absent'
try:
    resp=client.get('/')
finally:
    os.environ['DB_NAME']=saved_database
record('T12','数据库不可用','HTTP 503，显示数据库连接异常',{'http':resp.status_code,'message':'数据库连接异常' in resp.content.decode()},resp.status_code==503 and '数据库连接异常' in resp.content.decode(),resp)

inbound('SFEXP420261008005')
p3=db.fetch_one('SELECT package_id,pickup_code FROM packages WHERE tracking_no=%s',['SFEXP420261008005'])
before=counters(); resp=pickup(p3['pickup_code'],verification_type='PHONE',actual_user_phone='13800001001'); after=counters()
page=client.get('/pickup/').content.decode()
record('T13','手机号核验与数据库一致','页面保留手机号核验，数据库保存PHONE',{'page_has_phone_option':'value="PHONE"' in page,'procedure_succeeded':after['pickups']==before['pickups']+1},'value="PHONE"' in page and after['pickups']==before['pickups']+1,resp)

resp=client.get('/inbound/'); text=resp.content.decode()
record('T14','列表手机号默认遮蔽','列表不显示完整测试手机号',{'full_phone_in_html':'13800001001' in text,'masked_phone':'138****1001' in text},'13800001001' not in text and '138****1001' in text,resp)

before=counters(); db.execute("UPDATE shelf_location SET status='DISABLED'")
try:
    resp=inbound('SFEXP420261008006'); after=counters()
finally:
    db.execute("UPDATE shelf_location SET status='AVAILABLE'")
record('T15','无可用库位','拒绝入库，包裹/通知/占用不变',{'unchanged':before==after,'http':resp.status_code},before==after and '可用货架' in resp.content.decode(),resp)

script=(project/'sql'/'02_programmability.sql').read_text(encoding='utf-8-sig')
statements=db.split_sql_script(script)
incomplete_comments=[x for x in statements if x.count('/*') != x.count('*/')]
record('T16','初始化脚本注释解析','注释中的分号不产生不完整SQL',{'incomplete_statements':len(incomplete_comments)},not incomplete_comments)

anonymous = Client()
response = anonymous.get('/')
record('T17','未登录访问管理页','跳转至登录页',{'http':response.status_code,'location':response.headers.get('Location','')},response.status_code==302 and '/login/' in response.headers.get('Location',''),response)

if has_auth:
    response=anonymous.post('/login/', {'username':auth_data['username'],'password':'wrong-password'})
    record('T18','错误密码','拒绝登录，继续不能访问管理页',{'login_http':response.status_code,'protected_http':anonymous.get('/').status_code},anonymous.get('/').status_code==302,response)
    response=anonymous.post('/login/', auth_data)
    record('T19','正常工作人员登录','登录后可访问工作台',{'login_http':response.status_code,'dashboard_http':anonymous.get('/').status_code},response.status_code==302 and anonymous.get('/').status_code==200)
    response=client.post('/inbound/', {'tracking_no':'SFEXP420261008007','recipient_name':'账号测试收件人','recipient_phone':'13800001001','operator_name':'伪造操作人'})
    package=db.fetch_one('SELECT package_id,pickup_code FROM packages WHERE tracking_no=%s',['SFEXP420261008007'])
    response=pickup(package['pickup_code'],operator_name='伪造操作人')
    saved=db.fetch_one('SELECT operator_name FROM pickup_record WHERE package_id=%s',[package['package_id']])
    record('T20','操作人来源防伪','取件记录使用登录账号名称',saved,saved['operator_name']==auth_data['username'],response)
    old_cookie=anonymous.cookies.get('sessionid').value
    response=anonymous.post('/logout/')
    replay=Client(); replay.cookies['sessionid']=old_cookie
    record('T21','退出及旧会话失效','退出后管理页和旧会话均不可访问',{'logout_http':response.status_code,'after_logout_http':anonymous.get('/').status_code,'old_cookie_http':replay.get('/').status_code},anonymous.get('/').status_code==302 and replay.get('/').status_code==302)
else:
    for code,title in [('T18','错误密码'),('T19','正常工作人员登录'),('T20','操作人来源防伪'),('T21','退出及旧会话失效')]:
        record(code,title,'具备工作人员登录、账号追溯和退出能力',{'implemented':False},False)

resp=client.get('/')
security={'management_page_without_login':anonymous.get('/').status_code,'login_implemented':has_auth,'ai_model_connected':False,'sms_gateway_connected':False}
payload={'runtime':runtime,'tests':records,'counters':counters(),'known_limits':security}
(out/'results.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
(out/'database_state.json').write_text(json.dumps({'packages':db.fetch_all('SELECT package_id,tracking_no,status,pickup_code,shelf_id FROM packages ORDER BY package_id'),'pickup_records':db.fetch_all('SELECT package_id,verification_type,is_proxy,operator_name FROM pickup_record ORDER BY pickup_id'),'inventory_logs':db.fetch_all('SELECT package_id,operation_type,quantity_change,operation_time FROM inventory_log ORDER BY inventory_log_id')},ensure_ascii=False,indent=2,default=str),encoding='utf-8')
print('Saved',out/'results.json')
