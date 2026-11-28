import os
import cv2
import pathlib
import requests
from datetime import datetime

if __package__:
    from .class_presence import newly_present_classes
else:
    from class_presence import newly_present_classes


class ChangeDetection:
    result_prev = []
    # 서버 주소와 계정은 실행 환경에 설정한다. 예: 로컬 서버는 http://127.0.0.1:8000
    HOST = os.environ.get('PHOTO_BLOG_HOST', 'http://127.0.0.1:8000')
    username = os.environ.get('PHOTO_BLOG_USERNAME', '')
    password = os.environ.get('PHOTO_BLOG_PASSWORD', '')
    token = ''
    title = ''
    text = ''

    def __init__(self, names, reliable_upload=False, retry_failed=False):
        if not self.username or not self.password:
            raise ValueError('PHOTO_BLOG_USERNAME and PHOTO_BLOG_PASSWORD must be set')
        self.result_prev = [0 for i in range(len(names))]

        self.queue = None
        if reliable_upload:
            from uploadqueue import UploadQueue
            self.queue = UploadQueue(pathlib.Path(__file__).parent / 'upload_records',
                                     self.HOST, self.username, self.password, retry_failed)
            return

        res = requests.post(self.HOST + '/api-token-auth/', {
            'username': self.username,
            'password': self.password,
        })
        res.raise_for_status()
        self.token = res.json()['token']  # 토큰 저장

    def add(self, names, detected_current, save_dir, image):
        previous = (i for i, flag in enumerate(self.result_prev) if flag != 0)
        current = (i for i, flag in enumerate(detected_current) if flag == 1)
        newly_detected = newly_present_classes(previous, current)
        self.title = names[newly_detected[-1]] if newly_detected else ''
        self.text = ''.join(f'{names[i]}, ' for i in newly_detected)
        self.result_prev = detected_current[:]  # 객체 검출 상태 저장

        if newly_detected:
            self.send(save_dir, image)

    def send(self, save_dir, image, image_size=(320, 240)):
        if self.queue is not None:
            dst = image if image_size is None else cv2.resize(image, image_size, interpolation=cv2.INTER_AREA)
            return self.queue.enqueue(dst, self.title, self.text)
        now = datetime.now()
        now.isoformat()

        today = datetime.now()
        save_path = os.getcwd() / save_dir / 'detected' / str(today.year) / str(today.month) / str(today.day)
        pathlib.Path(save_path).mkdir(parents=True, exist_ok=True)

        full_path = save_path / '{0}-{1}-{2}-{3}.jpg'.format(
            today.hour, today.minute, today.second, today.microsecond
        )

        dst = image if image_size is None else cv2.resize(image, dsize=image_size, interpolation=cv2.INTER_AREA)
        cv2.imwrite(full_path, dst)
        # 인증이 필요한 요청에 아래의 headers를 붙임
        headers = {'Authorization': 'Token ' + self.token, 'Accept': 'application/json'}

        # Post Create
        data = {
            'title': self.title,
            'text': self.text,
            'created_date': now,
            'published_date': now,
        }
        file = {'image': open(full_path, 'rb')}
        res = requests.post(self.HOST + '/api_root/Post/', data=data, files=file, headers=headers)
        print(res)
        return res
