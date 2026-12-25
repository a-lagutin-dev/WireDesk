from playwright.sync_api import sync_playwright
import subprocess,os
with subprocess.Popen(['/tmp/wdtest'],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
 try:
  url=proc.stdout.readline().decode().strip()
  with sync_playwright() as pw:
   p=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']).new_page(viewport={'width':1140,'height':750})
   p.on('pageerror',lambda e: print('ERROR',e))
   p.on('console',lambda msg:print(msg.text[:100]))
   p.set_default_timeout(30000)
   p.goto(url)
   def click(a):p.locator('[data-a="'+a+'"]').first.click()
   p.wait_for_selector('.hero')
   p.screenshot(path='/tmp/wiredesk-smoke.png')
   click('edit')
   p.fill('#Name','Домашний VPS')
   p.fill('#Config',p.input_value('#Config').replace('PublicKey = ','PublicKey = '+p.input_value('#Config').splitlines()[1].split(' = ')[1]).replace('Endpoint = ','Endpoint = example.org:51820'))
   click('check');p.wait_for_selector('pre')
   click('saveP');p.wait_for_selector('em')
   click('tab:2');click('server');p.fill('#Name','VPS');p.fill('#Host','example.org');click('saveS');p.wait_for_selector('[data-a="inspect:0"]')
   click('server:0');p.select_option('#Mode','qWDTT');p.wait_for_selector('#Pin');click('close')
   p.reload();p.wait_for_selector('em')
   click('tab:1');click('export:0');p.locator('dialog[open] .primary').last.click();p.wait_for_selector('pre');assert os.path.exists(p.inner_text('pre'))
   path=p.inner_text('pre')
   click('close')
   with p.expect_file_chooser() as picker:
    click('import')
   picker.value.set_files(path)
   p.wait_for_selector('#Config')
   assert 'Endpoint = example.org' in p.input_value('#Config')
   click('close')
   click('tab:2');click('server:0');p.select_option('#Mode','qWDTT')
   p.fill('#Token','mock');p.fill('#Pin','sha256/test');click('saveS')
   actions=[]
   def respond(route):
    d=route.request.post_data_json
    if d['Action']=='list':
     route.fulfill(json=[dict(label='Paused' if 'deactivate' in actions else 'Demo',max_devices=2,password='sample',expires_at=1900000000)])
    elif d['Action'] in ['create','update','deactivate']:
     actions.append(d['Action'])
     route.fulfill(json={'ok':True})
    else:route.continue_()
   p.route('**/api',respond)
   click('list:0');click('sub');p.fill('#Label','New');click('apply')
   click('sub:0');p.fill('#Days','60');click('apply')
   click('toggle:0');p.locator('dialog[open] .primary').last.click()
   p.wait_for_selector('[data-a="toggle:0"]')
   p.get_by_text('Paused',exact=True).wait_for()
   p.unroute_all(behavior='wait')
   assert actions==['create','update','deactivate'],actions
   p.context.browser.close()
   print('UI OK')
 finally:proc.stdin.write(b'x');proc.stdin.flush()
