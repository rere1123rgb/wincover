# -*- coding: utf-8 -*-
"""판 번호와 업데이트 확인 주소. build_release.ps1 이 빌드할 때 이 파일을 다시 쓴다.

BUILD 가 0 이거나 UPDATE_URL 이 비어 있으면 개발용 빌드로 보고 업데이트를 확인하지 않는다.
"""
BUILD = 0            # 묶은 시각 yyyyMMddHHmm
UPDATE_URL = ""      # 판 정보 json 주소
