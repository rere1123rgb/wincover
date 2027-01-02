# -*- coding: utf-8 -*-
"""버전 번호와 업데이트 확인 주소. build_release.ps1 이 빌드할 때 이 파일을 다시 쓴다.

BUILD 가 0 이거나 UPDATE_URL 이 비어 있으면 개발용 빌드로 보고 업데이트를 확인하지 않는다.
"""
BUILD = 0            # 묶은 시각 yyyyMMddHHmm
NAME = ""            # 화면에 보일 버전 이름(2026.12.24, 같은 날 두 번째부터 2026.12.24.2). 배포한 태그와 같다
UPDATE_URL = ""      # 버전 정보 json 주소
