#!/usr/bin/env python3
"""Render one workspace Office/PDF file offline, without access to the host's data."""
from __future__ import annotations
import argparse,hashlib,json,os,pathlib,resource,signal,stat,subprocess,tempfile
PUBLIC=pathlib.Path('/usr/local/lib/novsky-artifacts')
MAX_INPUT=50*1024*1024
class RenderError(ValueError):pass

def safe_read(path,limit,owner,dir_fd=None):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dir_fd)
 try:
  before=os.fstat(fd)
  if not stat.S_ISREG(before.st_mode) or before.st_uid!=owner or before.st_nlink!=1 or before.st_size>limit:raise RenderError('unsafe or oversized file')
  chunks=[];total=0
  while True:
   b=os.read(fd,min(1024*1024,limit+1-total))
   if not b:break
   total+=len(b)
   if total>limit:raise RenderError('oversized file')
   chunks.append(b)
  after=os.fstat(fd)
  if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns):raise RenderError('source changed while being read')
  return b''.join(chunks)
 finally:os.close(fd)

def relative_source(cwd,name):
 parts=pathlib.PurePosixPath(name).parts
 if not parts or name.startswith('/') or any(p in ('..','.') for p in name.split('/')):raise RenderError('source must be a relative workspace file')
 path=cwd
 for part in parts:
  path=path/part
  if path.is_symlink():raise RenderError('linked source refused')
 return path

def workspace_source(cwd,name):
 relative_source(cwd,name)  # validate the grammar before opening anything
 parts=pathlib.PurePosixPath(name).parts
 parent=os.open(cwd,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  for part in parts[:-1]:
   child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
   os.close(parent);parent=child
   info=os.fstat(parent)
   if info.st_uid!=os.geteuid() or info.st_mode&0o022:raise RenderError('unsafe source directory')
  return safe_read(parts[-1],MAX_INPUT,os.geteuid(),dir_fd=parent)
 finally:os.close(parent)

def public_configuration(public=PUBLIC):
 owner=public.lstat().st_uid
 if owner not in (0,65534) or owner==os.geteuid():raise RenderError('renderer configuration unsafe')
 meta=json.loads(safe_read(public/'CURRENT.json',128*1024,owner))
 if set(meta)!={'schemaVersion','version','helperSha256'} or meta['schemaVersion']!=1:raise RenderError('renderer configuration invalid')
 version=meta['version']
 if not isinstance(version,str) or len(version)!=64 or any(c not in '0123456789abcdef' for c in version):raise RenderError('renderer configuration invalid')
 config=public/'versions'/version
 for path in [public,public/'versions',config]:
  info=path.lstat()
  if not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o022:raise RenderError('renderer configuration unsafe')
 encoded=safe_read(config/'manifest.json',128*1024,owner)
 if hashlib.sha256(encoded).hexdigest()!=version:raise RenderError('renderer manifest changed')
 manifest=json.loads(encoded)
 if not isinstance(manifest,dict) or len(manifest)>1024 or manifest.get('artifact-render.py')!=meta['helperSha256']:raise RenderError('renderer manifest invalid')
 for name,digest in manifest.items():
  target=relative_source(config,name);data=safe_read(target,16*1024*1024,owner)
  if hashlib.sha256(data).hexdigest()!=digest:raise RenderError('renderer configuration changed')
 return config

def offline_command(work,args,config):
 # Only the immutable public renderer configuration and this one input/output
 # directory are available. No account, vault, other workspace or network.
 box=['/usr/bin/bwrap','--unshare-user','--unshare-pid','--unshare-net','--die-with-parent','--ro-bind','/','/','--proc','/proc','--dev','/dev']
 for path in ['/home','/root','/opt','/srv','/var','/run','/tmp','/etc']:box+=['--tmpfs',path]
 for path in ['/etc/ld.so.cache','/etc/localtime','/etc/passwd','/etc/group']:
  if os.path.exists(path):box+=['--ro-bind',path,path]
 box+=['--ro-bind',str(config),str(config),'--bind',str(work),str(work),'--chdir',str(work),'--']
 env={'PATH':'/usr/local/bin:/usr/bin:/bin','LANG':'C.UTF-8','HOME':str(work),'TMPDIR':str(work/'tmp'),'XDG_CACHE_HOME':str(work/'cache'),'SAL_USE_VCLPLUGIN':'svp','FONTCONFIG_FILE':str(config/'fonts/fonts.conf'),'FONTCONFIG_PATH':str(config/'fonts')}
 def limits():
  resource.setrlimit(resource.RLIMIT_CPU,(100,100));resource.setrlimit(resource.RLIMIT_AS,(2*1024**3,2*1024**3));resource.setrlimit(resource.RLIMIT_FSIZE,(100*1024**2,100*1024**2));resource.setrlimit(resource.RLIMIT_NOFILE,(256,256))
 def run(command,confined=None):
  def prepare():
   limits()
   if confined:landlock(*confined)
  child=subprocess.Popen(command,env=env,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,preexec_fn=prepare)
  try:_,err=child.communicate(timeout=120)
  except subprocess.TimeoutExpired:
   os.killpg(child.pid,signal.SIGKILL);child.communicate(timeout=15);raise RenderError('rendering time limit exceeded')
  return child.returncode,err or b''
 code,err=run(box+args)
 # One agent, 15.11.2026: a company member's chat runs inside Claude Code's own sandbox (bwrap with --disable-userns), where
 # no nested namespace can be made, and every render ended «unavailable». There the same command runs under Landlock
 # instead: it reads the system, this configuration and this folder only, writes only this folder, opens no TCP; the
 # rest of the home stays as closed as the box keeps it. Anywhere else a failed box is never skipped.
 if code and err.startswith(b'bwrap:') and b'namespace' in err and in_member_sandbox():
  readable=['/usr','/bin','/sbin','/lib','/lib32','/lib64','/libx32','/etc','/proc','/sys',str(config)]
  code,_=run(args,confined=(readable,[str(work),'/dev'],['/tmp','/var/tmp']))
 if code:raise RenderError('renderer failed; source retained')

def in_member_sandbox():
 # A user namespace other than the host's, where the agent's own bot files are hidden: a company member's session. The
 # main session (or an agent in a plain container) reads them.
 try:
  if open('/proc/self/uid_map').read().split()==['0','0','4294967295']:return False
 except OSError:return False
 return not os.access(pathlib.Path.home()/'.claude/channels/telegram/.env',os.R_OK)

def landlock(readable,writable,sockets=()):
 # Linux Landlock needs no namespace. Runs in the child before exec; any failure stops the render (nothing runs open).
 import ctypes
 libc=ctypes.CDLL(None,use_errno=True);call=libc.syscall;call.restype=ctypes.c_long
 abi=call(444,None,ctypes.c_size_t(0),ctypes.c_uint32(1))  # landlock_create_ruleset(VERSION)
 if abi<1:raise OSError(ctypes.get_errno(),'Landlock unavailable')
 handled=(1<<(13 if abi==1 else 14 if abi==2 else 15 if abi<5 else 16))-1
 attr=(ctypes.c_uint64*2)(handled,3 if abi>=4 else 0)  # no rule allows TCP bind or connect
 ruleset=call(444,ctypes.byref(attr),ctypes.c_size_t(16 if abi>=4 else 8),ctypes.c_uint32(0))
 if ruleset<0:raise OSError(ctypes.get_errno(),'Landlock ruleset')
 class Beneath(ctypes.Structure):
  _pack_=1;_fields_=[('allowed',ctypes.c_uint64),('parent',ctypes.c_int32)]
 # read: execute, read file, read dir; sockets: LibreOffice makes its pipe in /tmp or /var/tmp (paths it has fixed),
 # inside the member sandbox an empty folder of its own: make and remove a socket there, read nothing.
 for paths,access in ((readable,0b1101),(writable,handled),(sockets,(1<<9)|(1<<5))):
  for path in paths:
   try:fd=os.open(path,os.O_PATH|os.O_CLOEXEC)
   except OSError:continue  # a system folder this host lacks is simply not allowed
   try:
    if call(445,ruleset,1,ctypes.byref(Beneath(access,fd)),ctypes.c_uint32(0)):raise OSError(ctypes.get_errno(),'Landlock rule')
   finally:os.close(fd)
 if libc.prctl(38,1,0,0,0) or call(446,ruleset,ctypes.c_uint32(0)):raise OSError(ctypes.get_errno(),'Landlock restrict')
 os.close(ruleset)

def render(name,cwd=None,public=PUBLIC):
 if os.geteuid()==0:raise RenderError('run as the agent, never root')
 cwd=pathlib.Path.cwd() if cwd is None else pathlib.Path(cwd)
 if cwd.is_symlink() or cwd.resolve()!=cwd or cwd.stat().st_uid!=os.geteuid():raise RenderError('workspace is not owned by the caller')
 source=relative_source(cwd,name);ext=source.suffix.lower()
 if ext not in ['.docx','.pptx','.xlsx','.pdf']:raise RenderError('use docx, pptx, xlsx or pdf')
 data=workspace_source(cwd,name);config=public_configuration(public)
 work=pathlib.Path(tempfile.mkdtemp(prefix='.artifact-render-',dir=cwd));os.chmod(work,0o700)
 for name in ['tmp','cache','out']:(work/name).mkdir(mode=0o700)
 target=work/('source'+ext);target.write_bytes(data);target.chmod(0o600)
 out=work/'out';pdf=out/'source.pdf';verified=False
 try:
  if ext=='.pdf':pdf.write_bytes(data);pdf.chmod(0o600)
  else:
   uri=config.as_uri();profile=(work/'profile').as_uri()
   layers='xcsxcu:'+uri+'/registry res:'+uri+'/registry user:!'+profile+'/user/registrymodifications.xcu'
   offline_command(work,['/usr/bin/libreoffice','-env:CONFIGURATION_LAYERS='+layers,'-env:UserInstallation='+profile,'--headless','--convert-to','pdf','--outdir',str(out),str(target)],config)
  pdf_data=safe_read(pdf,100*1024**2,os.geteuid())
  if not pdf_data.startswith(b'%PDF-'):raise RenderError('renderer produced no PDF')
  offline_command(work,['/usr/bin/pdftoppm','-f','1','-singlefile','-scale-to','1600','-png',str(pdf),str(out/'preview')],config)
  preview=out/'preview.png';preview_data=safe_read(preview,32*1024**2,os.geteuid())
  if not preview_data.startswith(b'\x89PNG\r\n\x1a\n'):raise RenderError('renderer produced no preview')
  for path in [pdf,preview]:path.chmod(0o600)
  verified=True
  return {'ok':True,'inputSha256':hashlib.sha256(data).hexdigest(),'pdf':str(pdf.relative_to(cwd)),'pdfSha256':hashlib.sha256(pdf_data).hexdigest(),'preview':str(preview.relative_to(cwd)),'previewSha256':hashlib.sha256(preview_data).hexdigest(),'offline':True}
 finally:
  # The untrusted source and private profile are temporary; only verified
  # outputs remain in the workspace for inspection and reply_file.
  import shutil
  target.unlink(missing_ok=True)
  for directory in ['tmp','cache','profile']:shutil.rmtree(work/directory,ignore_errors=True)
  if not verified:shutil.rmtree(work,ignore_errors=True)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('source');args=p.parse_args()
 try:print(json.dumps(render(args.source)))
 except (OSError,ValueError,subprocess.SubprocessError):print(json.dumps({'ok':False,'reason':'Rendering unavailable or refused. The original file is retained; check the source, workspace and installed artifact tools.'}));raise SystemExit(1)
