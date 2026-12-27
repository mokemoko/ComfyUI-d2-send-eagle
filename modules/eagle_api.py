from os import name
from typing import Dict, Optional, TypedDict, Union, List
import base64
import os
import re
import mimetypes
import requests

class FolderInfo(TypedDict):
    id: str
    name: str


class EagleAPI:
    # 別マシンの Eagle に送る時は環境変数 EAGLE_URL (http://<host>:41595) と EAGLE_TOKEN を設定する
    # (localhost 以外からの接続には API トークンが必須。Eagle の 環境設定 > 開発者 に表示される)
    def __init__(self, base_url=None):
        self.base_url = (base_url or os.environ.get("EAGLE_URL") or "http://localhost:41595").rstrip("/")
        self.token = os.environ.get("EAGLE_TOKEN", "")
        self.folder_list: Optional[List[FolderInfo]] = None

    # #########################################
    # 画像をEagleに送信
    # addFromPath は Eagle がファイルを読みに行くので、ComfyUI が別マシンだと読めず、同一マシンでも反映が遅い。
    # 画像本体を data: URL にして addFromURL で送る
    def add_item_from_path(self, data, folder_id=None):
        path = data.pop("path")
        with open(path, "rb") as f:
            data["url"] = f"data:{mimetypes.guess_type(path)[0]};base64," + base64.b64encode(f.read()).decode()
        if folder_id:
            data["folderId"] = folder_id
        return self._send_request("/api/item/addFromURL", method="POST", data=data)


    # #########################################
    # フォルダ名 or ID で該当フォルダを探してIDを返す
    # 存在しなければ作成してIDを返す
    def find_or_create_folder(self, name_or_id:str) -> str:
        folder = self._find_folder(name_or_id)

        if folder:
            return folder.get("id", "")
        return self._create_folder(name_or_id)


    # #########################################
    # フォルダ名 or ID で該当フォルダを取得
    # 存在しないなら None を返す
    def _find_folder(self, name_or_id:str) -> Optional[FolderInfo]:
        self._ensure_folder_list()

        if(self.folder_list is not None):
            # 名前とIDの両方で検索
            for folder in self.folder_list:
                if folder["name"] == name_or_id or folder["id"] == name_or_id:
                    return folder

        return None


    # #########################################
    # フォルダを作成
    # 作成できない or 名前指定がなければ "" を返す
    def _create_folder(self, name:str) -> str:
        if(not name):
            return ""

        try:
            data = {"folderName": name}
            response = self._send_request("/api/folder/create", method="POST", data=data)
            new_folder_id = response.get("data", {}).get("id", "")

           # フォルダリストを更新
            if new_folder_id and self.folder_list is not None:
                self.folder_list.append({"id": new_folder_id, "name": name})

            return new_folder_id

        except requests.RequestException:
            return ""


    # #########################################
    # Eagle のフォルダID、名前の一覧を取得
    def _ensure_folder_list(self):
        if self.folder_list is None:
            self._get_all_folder_list()

    def _get_all_folder_list(self):
        try:
            json = self._send_request("/api/folder/list")
            self.folder_list = self._extract_id_name_pairs(json["data"])
        except requests.RequestException:
            self.folder_list = []


    # #########################################
    # Private method for sending requests
    def _send_request(self, endpoint, method="GET", data=None):
        url = self.base_url + endpoint
        headers = {"Content-Type": "application/json"}
        # トークンは GET ではクエリ、POST では本文に入れる (POST でクエリに入れると 401)
        token = {"token": self.token} if self.token else {}

        try:
            if method == "GET":
                response = requests.get(url, headers=headers, params=token)
            elif method == "POST":
                response = requests.post(url, headers=headers, json={**(data or {}), **token})
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")

            response.raise_for_status()
            return response.json()

        except requests.RequestException as e:
            # 例外の文面には URL (= トークン) が入るので伏せる
            message = re.sub(r"token=[^&\s]+", "token=***", str(e))
            print(f"Eagle request failed: {message}")
            raise requests.RequestException(message) from None


    # #########################################
    # フォルダリストを作成
    def _extract_id_name_pairs(self, data):
        result = []

        def recursive_extract(item):
            if isinstance(item, dict):
                if 'id' in item and 'name' in item:
                    result.append({'id': item['id'], 'name': item['name']})
                if 'children' in item and isinstance(item['children'], list):
                    for child in item['children']:
                        recursive_extract(child)
            elif isinstance(item, list):
                for element in item:
                    recursive_extract(element)

        recursive_extract(data)
        return result
