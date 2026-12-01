# applications/app_file.py
import os
import time
from utils.logger import log

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED_DIR = os.path.join(ROOT_DIR, "shared_data")


def write_shared_file(node_id, data):
    """Ghi dữ liệu vào file dùng chung và file riêng của Node"""
    node_data_dir = os.path.join(SHARED_DIR, "node_data")
    os.makedirs(SHARED_DIR, exist_ok=True)
    os.makedirs(node_data_dir, exist_ok=True)
    
    file_chung = os.path.join(SHARED_DIR, "shared_data.txt")
    file_rieng = os.path.join(node_data_dir, f"node_{node_id}.txt")
    
    log(node_id, f"DANG GHI FILE: {data}", "WARNING")
    time.sleep(2) # Giả lập thời gian ghi
    
    dong_du_lieu = f"[Node {node_id}] {data}\n"
    
    with open(file_chung, "a", encoding="utf-8") as f:
        f.write(dong_du_lieu)
    with open(file_rieng, "a", encoding="utf-8") as f:
        f.write(dong_du_lieu)
        
    log(node_id, "Ghi file thành công!", "SUCCESS")