"""Start a named research project on IPv4 loopback."""
from pathlib import Path
import argparse,json,sys,importlib.util,os
from .environment import use_project_environment
if __name__=='__main__':use_project_environment(module='board')
from . import project,storage,scheduler,demo
from .app import create_server
ROOT=Path(__file__).resolve().parents[1]

def build_parser():
    p=argparse.ArgumentParser(description='Start a local research collaboration project')
    p.add_argument('action',nargs='?',choices=['start','schedule','message'],default='start');p.add_argument('project',nargs='?')
    p.add_argument('--delete',metavar='MESSAGE_ID')
    p.add_argument('--data-dir',type=Path,default=ROOT/'data');p.add_argument('--port',type=int,default=os.environ.get('RESEARCH_BOARD_PORT','8780'))
    p.add_argument('--demo',action='store_true');p.add_argument('--init-only',action='store_true')
    p.add_argument('--language',default='zh-CN',help='First words of a new board and of the --demo sample: zh-CN or en')
    p.add_argument('--read-only',action='store_true',help='Serve existing data as a read-only preview')
    p.add_argument('--accounts',action='store_true',help='Enable explicitly initialized local accounts')
    p.add_argument('--question',default='');p.add_argument('--deliverable',default='');p.add_argument('--user-name',default='',help='What the owner is called on the board')
    return p

def parse_args(argv=None,*,parser=None):
    p=parser or build_parser();a=p.parse_args(argv)
    if not 1024<=a.port<=65535:p.error('Choose a port between 1024 and 65535')
    return a

def main():
    p=build_parser();a=parse_args(parser=p);root=a.data_dir.resolve()
    if a.action=='message':
        if a.project not in project.ASSISTANTS or not a.delete:p.error('Use message Claude|GPT|Gemini --delete MESSAGE_ID')
        try:result=project.delete_message(root,a.delete,a.project,assistant=True)
        except (ValueError,PermissionError) as error:p.error(str(error))
        print(json.dumps(result,ensure_ascii=True));return
    if a.action=='schedule':print(json.dumps(scheduler.refresh(root),ensure_ascii=False));return
    for module in ['PIL']:
        if importlib.util.find_spec(module) is None:p.error('Install dependencies: python -m pip install -r requirements.txt')
    existing=storage.read(root/'project.json')
    if a.read_only and not existing:p.error('Initialize project data before previewing')
    if existing:
        said={key:value.strip() for key,value in dict(name=a.project,question=a.question,deliverable=a.deliverable,user_name=a.user_name).items() if value and value.strip()}
        if said.get('name',existing['name'])!=existing['name'] and existing['name'] not in project.UNNAMED:
            p.error(f'This folder already holds the project "{existing["name"]}". Leave the name out to open it, choose another --data-dir for a separate project, '
                    'or rename it with: python scripts/agent.py --as Claude about --name "NEW NAME"')
        if said and not a.read_only:
            try:project.about(root,**said)
            except ValueError as error:p.error(str(error))
    else:
        # Nothing here waits for a keyboard: an assistant's shell can look like a terminal with nobody in front of it.
        sample=demo.language_of(a.language);name=a.project or (demo.about(sample)['name'] if a.demo else 'New project' if sample=='en' else '新研究项目')
        if a.demo and not (a.question and a.deliverable):
            a.question=demo.about(sample)['question'];a.deliverable=demo.about(sample)['deliverable']
        project.initialize(root,name,a.question.strip(),a.deliverable.strip(),a.user_name.strip(),a.demo and sample,sample)
    if not a.read_only:scheduler.refresh(root)
    if a.init_only:print(json.dumps(dict(initialized=True,project=storage.read(root/'project.json')['name']),ensure_ascii=False));return
    try:
        if a.accounts:
            if a.read_only:p.error('Choose read-only preview or optional accounts')
            from .plugins.account_server import create_server as account_server
            server=account_server(root,a.port)
        else:server=create_server(root,a.port,read_only=a.read_only)
    except OSError:p.error('Port is occupied; choose another --port')
    print(f'http://127.0.0.1:{a.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
