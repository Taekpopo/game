# Render 실행용 연결 파일입니다. 실제 서버는 저장소 맨 바깥의 server.py 입니다.
import os
import runpy
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
runpy.run_path(os.path.join(ROOT, "server.py"), run_name="__main__")
