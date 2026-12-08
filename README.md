# ĐỒ ÁN MÔN CÁC HỆ THỐNG PHÂN TÁN

# TRIỂN KHAI GIẢI THUẬT TOKEN RING TRÊN MẠNG LAN

**Nhóm 4 · 06 Node · Python · TCP/IP**

Hệ thống hỗ trợ hai chế độ: **Local** (6 tiến trình trên cùng máy) và **LAN** (6 laptop độc lập kết nối cùng Wi-Fi/Hotspot). Hướng dẫn ưu tiên triển khai LAN trên Windows PowerShell; Local dùng để phát triển và kiểm thử trước khi triển khai thật.

## Mục lục

- [1. Giới thiệu](#1-giới-thiệu)
- [2. Kiến trúc và chức năng](#2-kiến-trúc-và-chức-năng)
- [3. Cài đặt](#3-cài-đặt)
- [4. Triển khai trên 6 laptop thật](#4-triển-khai-trên-6-laptop-thật)
- [5. Chạy Local trên một máy](#5-chạy-local-trên-một-máy)
- [6. Lệnh tương tác và Dashboard](#6-lệnh-tương-tác-và-dashboard)
- [7. Lưu trữ và đồng bộ dữ liệu](#7-lưu-trữ-và-đồng-bộ-dữ-liệu)
- [8. Kiểm thử chức năng](#8-kiểm-thử-chức-năng)
- [9. Benchmark và kiểm thử tự động](#9-benchmark-và-kiểm-thử-tự-động)
- [10. Cấu trúc mã nguồn](#10-cấu-trúc-mã-nguồn)
- [11. Xử lý lỗi và dừng hệ thống](#11-xử-lý-lỗi-và-dừng-hệ-thống)
- [12. Quản lý mã nguồn Git](#12-quản-lý-mã-nguồn-git)
- [13. Phạm vi và giới hạn](#13-phạm-vi-và-giới-hạn)
- [14. Thành viên](#14-thành-viên)

## 1. Giới thiệu

Đồ án xây dựng hệ thống phân tán gồm 06 Node (ID từ 0 đến 5), trao đổi thông điệp qua TCP Socket và sử dụng giải thuật Token Ring để điều phối quyền truy cập vùng găng (Critical Section). Mỗi Node có tiến trình, hàng đợi yêu cầu, đồng hồ logic, trạng thái Token và kho dữ liệu riêng.

Khi vòng hoạt động ổn định, Token lưu chuyển theo thứ tự `0 → 1 → 2 → 3 → 4 → 5 → 0`. Node chỉ thực hiện ứng dụng trong vùng găng khi nắm Token hợp lệ. Khi có Node không phản hồi, hệ thống tìm Node tiếp theo còn hoạt động; khi Token bị mất, các Node còn sống phối hợp phục hồi Token mới.

Hệ thống không yêu cầu máy chủ trung tâm cố định, cơ sở dữ liệu SQLite dùng chung hay thư mục chia sẻ qua mạng. Node 0 chỉ là ứng viên phục hồi khi nó là Node có ID nhỏ nhất trong nhóm thành viên đang được quan sát.

> **Trạng thái kiểm thử:** Các chức năng cơ bản, đồng bộ sự kiện, Benchmark, Mutual Exclusion và Stress Test đã được chạy trên Local trong quá trình phát triển. Các thay đổi cuối về Dashboard và Data Views cần được kiểm thử hồi quy. Kịch bản trên 6 laptop vật lý trong README là hướng dẫn triển khai và kết quả mong đợi, không phải kết quả LAN đã được xác nhận.

## 2. Kiến trúc và chức năng

### 2.1. Mô hình mạng

```mermaid
flowchart LR
    N0[Node 0] --> N1[Node 1]
    N1 --> N2[Node 2]
    N2 --> N3[Node 3]
    N3 --> N4[Node 4]
    N4 --> N5[Node 5]
    N5 --> N0
    D[Dashboard TCP] -.-> N0
    D -.-> N1
    D -.-> N2
    D -.-> N3
    D -.-> N4
    D -.-> N5
```

Các cạnh liền biểu diễn vòng chuyển Token thông thường; các cạnh nét đứt biểu diễn truy vấn giám sát. Heartbeat, thông báo vị trí Token, phục hồi và đồng bộ dữ liệu sử dụng kết nối TCP giữa các Node, không bị giới hạn ở các cạnh liền trên sơ đồ.

Dashboard là công cụ giám sát độc lập, không giữ Token và không tham gia bầu chọn. Có thể mở hoặc đóng Dashboard mà không dừng vòng Token.

### 2.2. Các thành phần chính

| Thành phần | Chức năng |
|---|---|
| TCP Socket | Gửi/nhận gói tin JSON, xác nhận bàn giao Token bằng ACK. |
| Peer Token State | Quản lý Epoch, UUID, Sequence, Session và trạng thái Token. |
| Heartbeat | Phát hiện Node còn hoạt động và Node không phản hồi qua TCP. |
| Bypass | Bỏ qua Node không hoạt động khi chọn đích chuyển Token. |
| Token Lost | Phát hiện không có tiến triển Token trong thời gian quy định. |
| Leader Election | Chọn ứng viên phục hồi theo ID nhỏ nhất trong tập thành viên quan sát được, phối hợp chuẩn bị Epoch mới. |
| Token Duplicate | Kiểm tra Epoch, UUID, Sequence, Node đích và Session; ACK lại gói trùng mà không cấp quyền xử lý lần nữa. |
| Node Join | Phát hiện Node khởi động lại, đồng bộ Epoch và dữ liệu bị thiếu. |
| Watchdog | Giới hạn lượt giữ Token giữa các thao tác và kết thúc tác vụ mô phỏng TREO khi hết lượt. |
| Queue | Lưu yêu cầu nhập từ người dùng và xử lý theo hàng đợi khi có Token. |
| Lamport / Vector Clock | Theo dõi thứ tự logic và thông tin nhân quả của các sự kiện được cập nhật. |
| Data Sync / Replication | Lưu sự kiện cục bộ, hợp nhất theo Event ID, đồng bộ dữ liệu giữa các Node. |
| Data Views | Tự động xuất TXT và JSON riêng cho File, Vote, Blockchain từ kho sự kiện. |
| Applications | File, Vote, Print, Game và Blockchain. |
| Dashboard / Logger | Theo dõi trạng thái Node, Token, đồng hồ, thống kê và nhật ký qua TCP. |
| Metrics / Benchmark | Ghi nhận thời gian bàn giao, vòng Token, vùng găng và kết quả kiểm thử tải. |

### 2.3. Quy trình chuyển Token và phục hồi

Token có các thông tin chính: `epoch` (thế hệ), `uuid` (định danh Token), `seq` (thứ tự bàn giao), `owner` (Node đích) và `session` (phiên khởi động của Node đích).

- `WAITING`: chưa giữ Token.
- `HELD`: giữ Token hợp lệ, có thể xử lý yêu cầu.
- `BUSY`: đang thực hiện thao tác vùng găng.
- `SENDING`: đang bàn giao Token và chờ ACK.

Khi bàn giao, Node tăng Sequence và gửi Token đến Node kế tiếp phù hợp với thành viên, Epoch và UUID hiện tại. Sau khi nhận ACK hợp lệ, Node gửi hoàn tất bàn giao. Nếu ACK chưa đến, chương trình có thể thử lại cùng gói tin; cơ chế xử lý trùng hạn chế việc thực thi Token hai lần.

Khi Token mất, ứng viên phục hồi phối hợp với các Node trong tập thành viên quan sát được để chuẩn bị Epoch mới và tạo Token mới. Đây không phải giao thức đồng thuận có quorum cố định; không bảo đảm duy nhất Token khi mạng bị phân vùng.

## 3. Cài đặt

### 3.1. Yêu cầu

- Python 3.10 trở lên; sử dụng cùng phiên bản Python trên các máy nếu có thể.
- Windows 10/11, PowerShell hoặc Windows Terminal. Với macOS/Linux cần điều chỉnh cú pháp shell và kiểm thử tương thích.
- Git để lấy mã nguồn.
- Thư viện Python: `colorama`, `prompt_toolkit`, `reportlab`, `matplotlib`.
- Khi chạy LAN: các máy cùng mạng tin cậy, có thể kết nối TCP trực tiếp.

### 3.2. Lấy mã nguồn

Sau khi nhánh `hoang-lan` đã được push lên GitHub, mỗi thành viên có thể tải bằng:

```powershell
git clone -b hoang-lan https://github.com/vohoang131005-cmd/TokenRing_Project.git
cd TokenRing_Project
```

Nếu đã có repository, bảo đảm không có thay đổi cục bộ cần giữ trước khi cập nhật:

```powershell
git status
git switch hoang-lan
git pull --ff-only origin hoang-lan
```

Tất cả laptop phải dùng cùng phiên bản mã nguồn (`git rev-parse --short HEAD`). Nếu nhánh chưa được push, clone/pull không chứa các thay đổi mới; cần sao chép bản mã nguồn hiện tại để kiểm thử trước.

### 3.3. Cài thư viện trên từng máy

```powershell
python --version
python -m pip install colorama prompt_toolkit reportlab matplotlib
```

Nếu dự án có `requirements.txt`, có thể cài theo tệp đó:

```powershell
python -m pip install -r requirements.txt
```

Kiểm tra cú pháp và import:

```powershell
python -m compileall -q main.py config.py core applications fault_tolerance distributed_properties utils benchmark
python -c "from main import Node; print('IMPORT OK')"
```

Các module `socket`, `threading`, `json`, `time`, `uuid`, `queue`, `asyncio`, `pathlib` thuộc thư viện chuẩn Python.

## 4. Triển khai trên 6 laptop thật

### Bước 1. Kết nối mạng và phân công Node

Kết nối 6 laptop vào cùng một Wi-Fi hoặc Hotspot điện thoại. Mạng phải cho phép các thiết bị khách kết nối trực tiếp với nhau; chỉ kết nối cùng SSID chưa đủ nếu mạng bật AP/client isolation.

Trên từng laptop, mở PowerShell và chạy:

```powershell
ipconfig
```

Lấy IPv4 của card Wi-Fi đang kết nối, không lấy IP VMware, VPN, Ethernet không sử dụng hay Default Gateway.

| Laptop | Node ID | IPv4 thực tế (điền khi triển khai) | TCP port |
|---|---:|---|---:|
| Máy 1 | 0 | ... | 5001 |
| Máy 2 | 1 | ... | 5002 |
| Máy 3 | 2 | ... | 5003 |
| Máy 4 | 3 | ... | 5004 |
| Máy 5 | 4 | ... | 5005 |
| Máy 6 | 5 | ... | 5006 |

### Bước 2. Cấu hình IP LAN

Mở `config_lan.json` và điền danh sách IPv4 thật theo đúng thứ tự Node 0 đến Node 5. Ví dụ dưới đây chỉ là địa chỉ minh họa:

```json
{
    "hosts": [
        "192.168.1.101",
        "192.168.1.102",
        "192.168.1.103",
        "192.168.1.104",
        "192.168.1.105",
        "192.168.1.106"
    ]
}
```

Sao chép **cùng một nội dung `config_lan.json` lên cả 6 laptop**. Các IP phải khác nhau và đúng IP thực tế; không dùng `127.0.0.1` ở LAN Mode. Nếu đổi mạng hoặc DHCP cấp IP mới, dừng các Node, cập nhật cấu hình trên mọi máy rồi khởi động lại.

Không cần sửa `HOSTS` thủ công trong `config.py` để chuyển chế độ. Chương trình chọn chế độ thông qua biến `TOKEN_RING_MODE`.

| Thông số | Giá trị cấu hình hiện tại |
|---|---|
| `TOTAL_NODES` | 6 |
| `PORTS` | 5001–5006, tương ứng Node 0–5 |
| `TOKEN_SPEED` | 1 giây |
| `TOKEN_HOLD_TIMEOUT` | 15 giây |
| `TOKEN_LOST_TIMEOUT` | 15 giây |
| `SOCKET_TIMEOUT` | 3 giây |
| `HEARTBEAT_INTERVAL` | 1 giây |
| `HEARTBEAT_TIMEOUT` | 5 giây |
| Local bind | `127.0.0.1` |
| LAN bind | `0.0.0.0` |

Kiểm tra cấu hình trên mỗi laptop:

```powershell
$env:TOKEN_RING_MODE = "lan"
python -c "from config import MODE, HOSTS, PORTS, BIND_HOST; print(MODE, HOSTS, PORTS, BIND_HOST)"
Get-FileHash .\config_lan.json
```

Kết quả phải có `lan`, đúng 6 IP, 6 cổng và `0.0.0.0`. Hash cấu hình phải giống nhau giữa các máy.

### Bước 3. Cấu hình Windows Firewall

Chỉ sử dụng mạng tin cậy. Nếu Firewall chặn kết nối, mở PowerShell bằng **Run as administrator** trên từng máy, kiểm tra profile:

```powershell
Get-NetConnectionProfile
```

Ví dụ máy Node 0, cho phép inbound TCP đúng cổng trên mạng Private:

```powershell
New-NetFirewallRule -DisplayName "TokenRing LAN Node0" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5001 -RemoteAddress LocalSubnet -Profile Private
```

Máy Node 1 đổi tên thành `TokenRing LAN Node1` và cổng 5002; tương tự đến Node 5/cổng 5006. Không cần mở cả sáu cổng trên mỗi laptop khi mỗi laptop chỉ chạy một Node.

Quy tắc này chỉ áp dụng cho profile Private. Nếu mạng là Public, chỉ chuyển sang Private khi đó thực sự là mạng tin cậy và được phép, hoặc nhờ người quản trị cấu hình quy tắc phù hợp. Không tắt toàn bộ Firewall, không cấu hình port forwarding ra Internet.

### Bước 4. Khởi động các Node

Mỗi laptop mở PowerShell tại thư mục gốc dự án. Ví dụ máy Node 0:

```powershell
$env:TOKEN_RING_MODE = "lan"
python main.py 0
```

Các máy còn lại dùng đúng ID:

| Laptop | Lệnh sau khi đặt `TOKEN_RING_MODE = lan` |
|---|---|
| Máy 1 | `python main.py 0` |
| Máy 2 | `python main.py 1` |
| Máy 3 | `python main.py 2` |
| Máy 4 | `python main.py 3` |
| Máy 5 | `python main.py 4` |
| Máy 6 | `python main.py 5` |

Không chạy cả 6 lệnh trên từng laptop. Không khởi động hai tiến trình cùng Node ID trong cùng hệ thống. Không bắt buộc mở Node 0 trước hoặc mở đủ 6 Node trong 5 giây. Sau khởi động, chờ thành viên ổn định và cơ chế khởi tạo/phục hồi Token hoàn thành; có thể mất khoảng 15 giây hoặc lâu hơn.

Nếu cần gắn nhãn Metrics theo đợt thử, đặt cùng `TOKEN_RING_TEST_ID` trên cả 6 máy **trước khi khởi động Node**, chẳng hạn:

```powershell
$env:TOKEN_RING_TEST_ID = "LAN-DEMO-01"
```

TEST ID chỉ phục vụ phân loại số liệu, không tham gia cấp quyền giữ Token.

### Bước 5. Kiểm tra kết nối TCP

Sau khi Node đích chạy, từ một laptop khác kiểm tra IP và cổng thật. Ví dụ Node 1 dùng IP `192.168.1.102`:

```powershell
Test-NetConnection 192.168.1.102 -Port 5002
```

Mong đợi `TcpTestSucceeded : True`. Lặp lại cho các Node còn lại, kiểm tra kết nối hai chiều và giữa các cặp máy cần giao tiếp. Ping chỉ là kiểm tra bổ sung; ping thành công không bảo đảm cổng TCP đã mở, và ping thất bại có thể do ICMP bị chặn.

### Bước 6. Mở Dashboard

Trên laptop bất kỳ có kết nối đến cả 6 Node, mở thêm PowerShell tại thư mục dự án:

```powershell
$env:TOKEN_RING_MODE = "lan"
python utils/log_viewer.py
```

Khi hệ thống ổn định, Dashboard dự kiến hiển thị:

```text
Mode: LAN
Online: 6/6
ONLINE RING: 0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 0
RECOVERY CANDIDATE: NODE 0
```

Kiểm tra các Node cùng Epoch/UUID và Sequence bàn giao tăng dần. `ONLINE RING` là vòng thành viên quan sát được; không tự nó chứng minh Token đã đi qua đủ từng Node. Không mở Dashboard nhầm Local Mode. Biến môi trường phải được đặt lại trong cửa sổ PowerShell mới nếu cửa sổ đó chưa được thừa hưởng cấu hình.

## 5. Chạy Local trên một máy

Local dùng 6 tiến trình riêng, cùng `127.0.0.1` nhưng cổng khác nhau. Không cần cấu hình IP LAN hoặc mở Firewall ra mạng ngoài.

Tại thư mục dự án, chạy:

```powershell
$env:TOKEN_RING_MODE = "local"
Remove-Item Env:TOKEN_RING_TEST_ID -ErrorAction SilentlyContinue
0..5 | ForEach-Object {
    Start-Process powershell.exe -WorkingDirectory (Get-Location).Path -ArgumentList "-NoExit", "-Command", "python main.py $_"
}
```

Mở Dashboard trong PowerShell đã đặt Local Mode:

```powershell
python utils/log_viewer.py
```

Có thể chỉ mở Node 0, 1, 2 trước (`0..2` thay cho `0..5`), rồi mở Node 3, 4, 5 để kiểm tra JOIN. Hoặc chạy từng Node bằng `python main.py 0`, `python main.py 1`, ... trong các cửa sổ riêng đã đặt mode phù hợp.

`python main.py 0 --headless` hỗ trợ chạy không giao diện tương tác toàn màn hình, phục vụ kiểm thử tự động. Không khởi động trùng Node đang chạy.

## 6. Lệnh tương tác và Dashboard

### 6.1. Lệnh nhập trực tiếp vào giao diện Node

| Lệnh | Chức năng |
|---|---|
| `Xin chao tu Node 1` | Ghi văn bản (FILE). |
| `VOTE A` / `VOTE B` | Bỏ phiếu A hoặc B. |
| `PRINT` | Xuất PDF chứa dữ liệu FILE riêng của Node. |
| `PRINT VOTE` | Xuất PDF lịch sử Vote riêng và kết quả tổng hợp tại thời điểm in. |
| `GAME` | Tung xúc xắc, hiển thị kết quả từ 1 đến 6. |
| `BLOCK giao dich 100 dong` | Tạo sự kiện Blockchain. |
| `TREO` | Treo khi đang giữ Token. Watchdog nhường Token sau khi hết lượt. Node tiếp tục báo BI TREO và từ chối lệnh cho đến khi khởi động lại. |
| `TREO_CUNG` | Mô phỏng Node mất khả năng hoạt động khi nó nhận Token. |
| `Ctrl+C` | Dừng tiến trình trong Terminal. |

Nhập mỗi lệnh rồi nhấn Enter. Yêu cầu được đưa vào Queue, chỉ được xử lý khi Node có Token hợp lệ. `VOTE C`, `BLOCK` không có nội dung và cú pháp PRINT không hợp lệ phải được cảnh báo. Dữ liệu nhập thông thường được lưu như FILE; không cần thêm tiền tố `FILE`.

### 6.2. Dashboard và giao diện Node

Dashboard truy vấn các Node độc lập qua TCP, sử dụng Epoch/UUID/Sequence để tránh hiển thị lùi thông tin bàn giao. `TOKEN_POSITION` hỗ trợ các giao diện Node nhận biết vị trí Token gần nhất. Thông báo vị trí không cấp quyền giữ Token.

| Phím | Chức năng trên Dashboard |
|---|---|
| ↑ / ↓, Page Up / Page Down, cuộn chuột | Xem các khu vực trạng thái, Clock, thống kê và sự kiện. |
| `Ctrl+Home` / `Ctrl+End` | Về đầu / cuối Dashboard. |
| `F2` | Tạm dừng hoặc tiếp tục cập nhật giao diện. |
| `Q` hoặc `Ctrl+C` | Thoát Dashboard. |

Các lệnh tùy chọn:

```powershell
python utils/log_viewer.py --once
python utils/log_viewer.py --logs 10
python utils/log_viewer.py --interval 0.5
```

Dashboard sử dụng `prompt_toolkit`, không xóa toàn bộ màn hình bằng `cls` liên tục. Việc hiển thị là quan sát bất đồng bộ: có thể bỏ lỡ một lượt Token hoặc tạm hiển thị thông tin gần nhất, nhất là khi mạng chậm. Khi Node mất phản hồi, Dashboard không thể tự phân biệt máy treo, tiến trình dừng và mất kết nối mạng.

## 7. Lưu trữ và đồng bộ dữ liệu

### 7.1. Cấu trúc dữ liệu của mỗi Node

Ví dụ laptop Node 1 khi chạy LAN:

```text
runtime/
└── lan/
    └── node_1/
        ├── epoch.json
        ├── data/
        │   ├── events.json
        │   ├── shared_data.txt
        │   ├── node_1.txt
        │   ├── votes.json
        │   ├── vote_history.json
        │   └── blockchain.json
        ├── output/
        │   ├── NODE_1.pdf
        │   └── VOTE_NODE_1.pdf
        └── metrics/
            └── <session_id>.jsonl
```

Local có cấu trúc tương tự dưới `runtime/local/node_1/`. Trên 6 laptop thật, mỗi laptop lưu dữ liệu của Node mình trên ổ đĩa riêng, không cần nhìn thấy thư mục của laptop khác. File PDF chỉ được sinh khi có yêu cầu PRINT tương ứng; file Metrics xuất hiện khi có bản ghi đo.

| File | Nội dung |
|---|---|
| `data/events.json` | Kho sự kiện gốc của Node, bao gồm sự kiện do các Node khác tạo và đã đồng bộ. |
| `data/shared_data.txt` | Nội dung FILE của tất cả Node đã đồng bộ. |
| `data/node_1.txt` | Nội dung FILE do Node 1 tạo (tên thay đổi theo Node ID). |
| `data/votes.json` | Tổng phiếu A/B của kho dữ liệu cục bộ. |
| `data/vote_history.json` | Lịch sử bầu chọn riêng của Node. |
| `data/blockchain.json` | Chuỗi Block dựng từ các sự kiện BLOCK, gồm thông tin liên kết Hash. |
| `output/NODE_1.pdf` | PDF dữ liệu FILE riêng của Node 1. |
| `output/VOTE_NODE_1.pdf` | PDF lịch sử Vote riêng của Node 1. |
| `epoch.json` | Epoch/UUID được lưu phục vụ khởi động lại và phục hồi. |
| `metrics/<session_id>.jsonl` | Bản ghi Benchmark, CS_ENTER/CS_EXIT theo phiên chạy. |
| `logs/node_1.log` | Nhật ký hoạt động (thư mục `logs/` tại gốc dự án). |

### 7.2. Nguồn dữ liệu gốc và Data Views

`events.json` là nguồn dữ liệu gốc. Mỗi sự kiện có `event_id`, `type`, `node_id`, nội dung và thông tin thứ tự Token. Data Replication trao đổi sự kiện qua TCP và hợp nhất theo Event ID; không đồng bộ thêm từng TXT, PDF hay JSON trích xuất.

```mermaid
flowchart TD
    A[FILE / VOTE / BLOCK] --> E[events.json cục bộ]
    E <-->|Đồng bộ TCP| P[Kho events.json các Node khác]
    E --> V[Data Views]
    V --> F[shared_data.txt và node_X.txt]
    V --> B[votes.json và vote_history.json]
    V --> C[blockchain.json]
    E --> Q[PRINT / PRINT VOTE]
    Q --> PDF[PDF riêng của Node]
```

Data Views chạy ở luồng riêng, cập nhật file trích xuất định kỳ (khoảng 0,5 giây giữa các lần kiểm tra, cộng thời gian xử lý). Các file có thể tạm thời lệch nhau trong lúc xuất hoặc đồng bộ. Không chỉnh sửa chúng bằng tay và không dùng chúng làm nguồn ghi dữ liệu. PRINT lọc sự kiện theo loại FILE/VOTE và `node_id`, nên không in nhầm dữ liệu riêng của Node khác dù kho sự kiện chứa dữ liệu toàn hệ thống.

Khi Node bị tắt, dữ liệu đã lưu vẫn còn trên ổ đĩa. Khi JOIN lại, Node nhận sự kiện bị thiếu và tái tạo các file trích xuất. Không xóa riêng `events.json`, `epoch.json` hoặc các dữ liệu đang sử dụng trong lúc chạy.

## 8. Kiểm thử chức năng

Các bài dưới đây áp dụng cho cả LAN và Local. Đường dẫn minh họa dùng `runtime/lan/`; nếu chạy một máy, thay `lan` bằng `local`. Trên LAN, mở file tại laptop có đúng Node ID. Ghi lại số sự kiện và số phiếu ban đầu, không cần xóa dữ liệu cũ. Dùng nội dung thử khác nhau để phân biệt với lần chạy trước.

### 8.1. Ghi File và Mutual Exclusion

1. Bật đủ 6 Node và Dashboard, chờ Token lưu chuyển ổn định.
2. Tại Node 1 nhập `LAN01 xin chao tu Node 1`, tại Node 3 nhập `LAN01 xin chao tu Node 3` gần như đồng thời.
3. Quan sát hai Node lần lượt vào vùng găng và ghi dữ liệu. Node chưa có Token phải chờ.
4. Mở `runtime/lan/node_1/data/shared_data.txt` và `runtime/lan/node_3/data/shared_data.txt`. Sau đồng bộ, cả hai phải chứa hai nội dung mới.
5. Mở `node_1.txt` tại Node 1 và `node_3.txt` tại Node 3: mỗi file chỉ chứa nội dung do Node tương ứng tạo.
6. Quan sát thống kê FILE trên Dashboard tăng thêm 2.

**PASS:** Hai yêu cầu được ghi đúng một lần, dữ liệu đồng bộ; quan sát không thấy hai Node cùng xử lý vùng găng. Kiểm thử trực quan không thay thế phép đo Mutual Exclusion ở mục 9.

### 8.2. Queue

1. Tại Node 4, nhập nhanh ba dòng `LAN01 dong 1`, `LAN01 dong 2`, `LAN01 dong 3`, nhấn Enter sau từng dòng.
2. Quan sát log thêm vào hàng đợi và cột Queue giảm về 0 khi xử lý xong.
3. Mở `runtime/lan/node_4/data/node_4.txt`.

**PASS:** Có đủ ba nội dung mới theo đúng thứ tự nhập, không trùng hay mất yêu cầu. Cả ba có thể được xử lý trong một lượt giữ Token nếu chưa quá hạn Watchdog.

### 8.3. Vote

1. Ghi lại tổng phiếu A/B hiện tại.
2. Node 1 nhập `VOTE A`, Node 3 nhập `VOTE A`, Node 5 nhập `VOTE B`.
3. Mở `data/votes.json` trên các máy và xem `data/vote_history.json` của Node 1, 3, 5.
4. Tại Node 2 thử `VOTE C`.

**PASS:** Tổng A tăng 2, B tăng 1; các Node có cùng tổng phiếu sau đồng bộ; lịch sử riêng đúng Node; phiếu C bị từ chối.

### 8.4. PRINT và PRINT VOTE

1. Tại Node 1, Node 4 nhập `PRINT` sau khi đã ghi File ở các bài trước.
2. Mở `runtime/lan/node_1/output/NODE_1.pdf` và `runtime/lan/node_4/output/NODE_4.pdf` trên các laptop tương ứng.
3. Tại Node 1, Node 3 nhập `PRINT VOTE`, mở `output/VOTE_NODE_1.pdf` và `output/VOTE_NODE_3.pdf` của từng máy.

**PASS:** PDF được tạo/cập nhật, mở được; FILE riêng và lịch sử Vote riêng đúng Node, tổng phiếu trong PDF phản ánh thời điểm in. Không nhầm PDF đã tạo từ lần kiểm thử trước với PDF mới.

### 8.5. Game

Tại Node 2 và Node 5 nhập `GAME`. Quan sát log kết quả xúc xắc và Token tiếp tục chuyển sau khi xử lý.

**PASS:** Mỗi kết quả nằm trong 1–6, các yêu cầu hoàn thành, không tăng số sự kiện FILE/VOTE/BLOCK.

### 8.6. Blockchain

1. Node 1 nhập `BLOCK LAN01 Node 1 gui 100 dong`, Node 4 nhập `BLOCK LAN01 Node 4 gui 200 dong`.
2. Mở `data/blockchain.json` của hai Node và kiểm tra hai giao dịch mới.
3. Đối chiếu `previous_hash` của Block sau với `current_hash` của Block trước; Block đầu có Previous Hash gồm 64 số 0.
4. Nhập `BLOCK` không kèm nội dung để kiểm tra cú pháp.

**PASS:** Hai giao dịch được đồng bộ, liên kết Hash đúng, không tạo Block rỗng. Chuỗi được dựng từ các sự kiện đã đồng bộ; đây không phải blockchain bất biến hay có cơ chế đồng thuận blockchain riêng.

### 8.7. Bypass và JOIN

1. Đóng Node 2 khi nó đang chờ Token.
2. Quan sát Dashboard còn 5/6; vòng dự kiến `0 → 1 → 3 → 4 → 5 → 0`. Node tiền nhiệm có thể ghi log `Node 2 khong hoat dong! BYPASS`.
3. Nếu Token bị mất trong lúc đóng Node, chờ phục hồi trước khi tiếp tục.
4. Tại Node 1 nhập `LAN01 du lieu khi Node 2 offline`. Mở `data/shared_data.txt` của Node 1 và Node 2 để thấy Node 2 chưa có nội dung mới.
5. Khởi động lại Node 2 bằng `python main.py 2` trong LAN Mode.
6. Quan sát Dashboard trở về 6/6, Node 2 đồng bộ Epoch/UUID và nhận Token. Mở lại `shared_data.txt` của Node 2.

**PASS:** Vòng tự bỏ qua Node 2, các Node còn sống tiếp tục xử lý; khi JOIN lại Node 2 nhận được dữ liệu bị thiếu và quay về vòng.

### 8.8. Token Lost do Node bị treo

1. Khi đủ 6 Node ổn định, ghi lại Epoch và UUID (Dashboard, TECH INFO hoặc `epoch.json`).
2. Tại Node 3 nhập `TREO_CUNG`. Lệnh chỉ gây treo khi Node 3 nhận Token.
3. Quan sát log `GIA LAP MAY BI TREO CUNG!`, trạng thái `MAY DANG BI TREO...`; Dashboard báo Node 3 không phản hồi.
4. Chờ cơ chế phát hiện mất Token và phục hồi. Ngưỡng mất Token là 15 giây, thời gian thực tế có thể dài hơn do Heartbeat, ổn định thành viên và phối hợp phục hồi.
5. Quan sát log `KHOI TAO / PHUC HOI TOKEN`, Epoch tăng, UUID mới và vòng `0 → 1 → 2 → 4 → 5 → 0`.
6. Tại Node 4 nhập `GAME` để xác nhận Token mới hoạt động.

**PASS:** Các Node còn sống tiếp tục chuyển Token và thực hiện ứng dụng sau phục hồi. Nếu sau khoảng 90 giây chưa phục hồi, lưu log và Dashboard để điều tra; đây là mốc theo dõi kiểm thử, không phải cam kết thời gian phục hồi. Đóng tiến trình Node 3 đang treo rồi khởi động lại trước bài tiếp theo.

### 8.9. Kịch bản chịu lỗi nhiều Node và Leader Election

| Giai đoạn | Thao tác | Vòng mong đợi sau khi ổn định | Ứng viên phục hồi |
|---|---|---|---|
| 1 | Bật đủ 6 Node | 0 → 1 → 2 → 3 → 4 → 5 → 0 | Node 0 |
| 2 | Đóng Node 1 và Node 2 | 0 → 3 → 4 → 5 → 0 | Node 0 |
| 3 | Nhập `TREO_CUNG` tại Node 3 | 0 → 4 → 5 → 0 | Node 0 |
| 4 | Nhập `TREO_CUNG` tại Node 0 | 4 → 5 → 4 | Node 4 |
| 5 | Đóng các tiến trình treo, mở lại Node 0, 1, 2, 3 | 0 → 1 → 2 → 3 → 4 → 5 → 0 | Node 0 nếu cần phục hồi mới |

Chỉ chuyển sang giai đoạn tiếp theo khi vòng đã ổn định. Sau giai đoạn 3, Node 0 nhập `LAN01 file sau su co`, Node 4 nhập `VOTE A`, Node 5 nhập `BLOCK LAN01 recovery`. Mở các file dữ liệu tương ứng trên ba máy còn sống.

Sau giai đoạn 4, kiểm tra Node 4 ghi log phục hồi Token mới, Node 4 ghi thêm `LAN01 khong can Node 0`, Node 5 nhập `GAME`. Đối chiếu dữ liệu tại Node 4/5. Sau giai đoạn 5, kiểm tra các Node trở lại cùng Epoch/UUID, có dữ liệu mới đã phát sinh trong thời gian chúng Offline.

**PASS:** Hệ thống phục hồi và các ứng dụng tiếp tục chạy trong từng nhóm còn sống; không phụ thuộc Node 0 hay Dashboard. Kịch bản chỉ kiểm tra lỗi dừng/treo trong mạng còn kết nối, không chứng minh khả năng chịu phân hoạch mạng.

### 8.10. Watchdog

Khi đủ 6 Node, nhập `TREO` tại Node 3. Khi lệnh được lấy khỏi Queue, Dashboard ghi `BI TREO`; mũi tên `← TOKEN` vẫn ở dòng 3 trong lúc Node 3 còn giữ Token. Watchdog hết hạn sau 15 giây tính từ đầu lượt. Kiểm tra bàn giao 3 → 4, Epoch/UUID giữ nguyên. Vòng tiếp theo Node 2 bỏ qua Node 3 và gửi thẳng tới Node 4. Node 3 chỉ trả lời truy vấn giám sát và heartbeat để báo trạng thái, cùng ACK trùng của lượt cũ khi cần. Nó không xử lý yêu cầu ứng dụng, không nhận Token mới và tiếp tục treo cho đến khi đóng tiến trình rồi chạy lại. Các lệnh chưa xử lý trong Queue nằm trong bộ nhớ và mất khi khởi động lại.

Mũi tên bên phải dòng Node chỉ hiện khi Dashboard quan sát được chủ sở hữu Token hợp lệ. Trong lúc chờ xác nhận bàn giao, mũi tên có thể tạm biến mất.

Để thử với hàng đợi dài:

1. Khi đủ 6 Node, đưa nhanh khoảng 20 yêu cầu `GAME` vào Queue của Node 1 và nhập `GAME` tại Node 2.
2. Quan sát Node 1 xử lý liên tiếp; khi hết thời hạn giữ Token, log `WATCHDOG: Het luot giu Token` phải xuất hiện nếu vẫn còn công việc chờ.
3. Token chuyển đi; Node 2 có thể thực hiện GAME; Node 1 tiếp tục phần Queue còn lại ở lượt sau.

**PASS:** Không giữ Token vô hạn để xử lý hết hàng đợi. Watchdog không cưỡng chế ngắt thao tác đang chạy và không cứu được tiến trình đã treo; trường hợp `TREO_CUNG` do cơ chế Token Lost/Leader Election xử lý.

### 8.11. Token Duplicate, Clock và Dashboard

- **Token Duplicate:** kiểm thử đơn vị trên đối tượng PeerTokenState độc lập: nhận Token hợp lệ, nhận lại cùng gói tin, thử sai Session, UUID và Epoch. Mong đợi gói trùng được ACK nhưng không cấp quyền xử lý lần nữa; gói không hợp lệ bị từ chối. Không gửi Token thử nghiệm vào vòng đang chạy.
- **Lamport / Vector Clock:** quan sát TECH INFO khi nhập lệnh và truyền Token. Lamport không giảm trong cùng phiên chạy; khi nhận thông tin logic, cập nhật theo max rồi cộng 1. Vector Clock cập nhật max từng thành phần và tăng thành phần của Node nhận. Các Node không cần có Clock bằng nhau.
- **Dashboard:** kiểm tra 3/6 rồi 6/6, tắt/bật một Node, kiểm tra thống kê và log; cuộn tới cuối, dùng F2, Ctrl+Home/End; đóng Dashboard và xác nhận các Node vẫn chạy. Không coi thứ tự snapshot là lịch sử đầy đủ mọi lượt bàn giao.

### 8.12. Đối chiếu đồng bộ dữ liệu

Sau khi không còn yêu cầu mới, chờ dữ liệu hội tụ. Mở `events.json` và các Data Views trên từng laptop để kiểm tra nội dung. Để đối chiếu chính xác, chạy lệnh trên mỗi laptop với đúng ID, ví dụ Node 1:

```powershell
Get-FileHash runtime/lan/node_1/data/events.json -Algorithm SHA256
```

Gửi đủ 64 ký tự Hash về nhóm; sau đồng bộ, 6 Hash phải giống nhau. Không so sánh PDF, `node_X.txt` hoặc `vote_history.json` giữa các Node vì các file này chứa dữ liệu riêng. Trên Local có thể kiểm tra cả 6 file một lần:

```powershell
Get-FileHash runtime/local/node_*/data/events.json | Group-Object Hash | Select-Object Count, Name
```

Mong đợi một nhóm Hash có `Count = 6`. Khi chỉ còn Node 0, 4, 5 hoạt động, đối chiếu ba Node đó trước; các Node Offline sẽ hội tụ sau khi JOIN lại. Không coi Hash giống nhau là bằng chứng rằng không có sự kiện nào bị mất nếu chưa đối chiếu số lượng và nội dung yêu cầu thực tế.

## 9. Benchmark và kiểm thử tự động

### 9.1. Benchmark trên LAN hoặc Local

Để đo hiệu năng của vòng ổn định, bật đủ Node, chờ Token lưu chuyển nhiều vòng và ghi lại điều kiện thử: số Node, cấu hình máy, mạng, thời gian, tải ứng dụng và Dashboard đang bật hay tắt. Không trộn phiên chạy có sự cố với phiên dùng để so sánh hiệu năng bình thường.

Trên laptop Node 1, mở PowerShell tại thư mục dự án:

```powershell
$env:TOKEN_RING_MODE = "lan"
python benchmark/benchmark.py --node 1
```

Đổi `--node` thành đúng ID của laptop cần đo. Đối với Local, đặt mode `local` và chọn Node cần phân tích. Dùng `python benchmark/benchmark.py --help` để xem tùy chọn chọn Session và các tham số của phiên bản đang cài.

| Chỉ số | Ý nghĩa |
|---|---|
| Token round-trip latency | Thời gian Token quay về Node đo, tính bằng giây. Bao gồm thời gian giữ và xử lý tại các Node trong vòng. |
| Token handoff RTT | Thời gian từ gửi Token đến nhận ACK, tính bằng mili giây; không phải độ trễ mạng một chiều. |
| Min / Max / Mean / Median / P95 | Các thống kê trên mẫu thực tế. |
| Duplicate ACK | Số ACK trùng được ghi nhận, không đồng nghĩa với số lần vi phạm vùng găng. |

Nguồn số liệu: `runtime/lan/node_1/metrics/<session_id>.jsonl`. Biểu đồ được lưu trong `benchmark/charts/lan/node_1/<session_id>/`, gồm `round_trip_latency.png` và `token_handoff_rtt.png`. Mở hai ảnh để xem dao động thực tế. Chọn đúng Session mới, không sử dụng biểu đồ cũ làm minh chứng cho lần thử hiện tại.

### 9.2. Kiểm thử Mutual Exclusion tự động — chỉ Local

Script `benchmark/mutex_proof.py` đối chiếu thời điểm `CS_ENTER` và `CS_EXIT` trên các tiến trình của cùng máy, dùng đồng hồ monotonic chung của môi trường đó. Không dùng phép so sánh này trực tiếp trên 6 laptop khác nhau.

Tắt các Node cũ. Tạo TEST ID mới trong PowerShell rồi khởi động 6 Node từ cửa sổ này:

```powershell
$env:TOKEN_RING_MODE = "local"
$env:TOKEN_RING_TEST_ID = [guid]::NewGuid().ToString()
0..5 | ForEach-Object {
    Start-Process powershell.exe -WorkingDirectory (Get-Location).Path -ArgumentList "-NoExit", "-Command", "python main.py $_"
}
```

Nhập hai lần `GAME` tại mỗi Node. Sau khi tất cả 12 yêu cầu hoàn thành, chạy trong PowerShell giữ TEST ID:

```powershell
python benchmark/mutex_proof.py --test-id $env:TOKEN_RING_TEST_ID --expected 2
```

Mong đợi đủ 12 thao tác, 24 bản ghi vào/ra vùng găng, không lỗi bản ghi, không exception và không phát hiện chồng lấn. Kết quả PASS chỉ áp dụng cho tập thao tác đã đo. Nếu thiếu bản ghi thì phải bổ sung minh chứng, không coi thiếu dữ liệu là PASS.

### 9.3. Stress Test tự động — chỉ Local

Tắt toàn bộ Node đang chạy và Dashboard trước khi thử, để các cổng Local được giải phóng:

```powershell
$env:TOKEN_RING_MODE = "local"
Remove-Item Env:TOKEN_RING_TEST_ID -ErrorAction SilentlyContinue
python benchmark/stress_test.py --requests 5 --timeout 300
```

Chương trình tự khởi động 6 tiến trình Node headless, gửi 5 yêu cầu GAME thật cho mỗi Node (30 yêu cầu), thu thập Metrics và dừng các tiến trình do nó tạo. Có thể tăng lên 10 yêu cầu/Node:

```powershell
python benchmark/stress_test.py --requests 10 --timeout 300
```

Mở `runtime/local/stress_tests/<test_id>/stress_result.json` và các `node_X.log` cùng thư mục. Kiểm tra số yêu cầu thành công, lỗi, thời gian thực thi, Throughput (yêu cầu thành công/giây) và số lần chồng lấn vùng găng. Mong đợi tất cả yêu cầu thành công và không phát hiện chồng lấn.

### 9.4. Kiểm thử tải thủ công trên 6 laptop

Stress Test hiện chưa tự điều khiển sáu laptop qua LAN. Để thử tải thật, mỗi thành viên nhập 5 hoặc 10 yêu cầu `GAME` trên laptop của mình trong cùng đợt thử, ghi số yêu cầu đã nhập và số hoàn thành, quan sát Queue và lỗi. Lưu Metrics của từng máy; tính Throughput tổng hợp dựa trên khoảng thời gian thử được đo nhất quán, không trừ trực tiếp giá trị monotonic của hai laptop.

Có thể thu thập các bản ghi `TOKEN_HANDOFF` từ Metrics của các Node rồi sắp theo Epoch, UUID và Sequence để đối chiếu thứ tự bàn giao. Phân biệt gói retry/ACK trùng và các mẫu bị thiếu. Trong giai đoạn 6 Node ổn định, các lượt bàn giao được xác nhận đầy đủ phải theo vòng 0–1–2–3–4–5–0. Khi thành viên thay đổi, vòng hợp lệ cũng thay đổi. Đây là dữ liệu kiểm chứng tốt hơn việc chỉ nhìn vị trí Token trên Dashboard, nhưng vẫn không tự chứng minh tính loại trừ tương hỗ trong mọi tình huống mạng.

## 10. Cấu trúc mã nguồn

Cây dưới đây mô tả các thành phần chính của phiên bản hiện tại; không bắt buộc xóa các module cũ, `__init__.py` hoặc tài liệu khác còn trong repository nếu chưa rà soát phụ thuộc.

```text
TokenRing_Project/
├── main.py
├── config.py
├── config_lan.json
├── README.md
├── .gitignore
├── requirements.txt                 # nếu có
├── core/
│   ├── socket_handler.py
│   ├── heartbeat.py
│   ├── data_sync.py
│   ├── data_replication.py
│   ├── data_views.py
│   └── metrics.py
├── fault_tolerance/
│   ├── peer_token.py
│   ├── leader_election.py
│   ├── token_lost.py
│   ├── token_duplicate.py
│   └── watchdog.py
├── distributed_properties/
│   ├── lamport_clock.py
│   └── vector_clock.py
├── applications/
│   ├── app_file.py
│   ├── app_vote.py
│   ├── app_print.py
│   ├── app_blockchain.py
│   └── app_game.py
├── utils/
│   ├── logger.py
│   ├── ui.py
│   └── log_viewer.py
├── benchmark/
│   ├── benchmark.py
│   ├── mutex_proof.py
│   ├── stress_test.py
│   └── charts/                      # sinh tự động
├── runtime/                         # sinh tự động
│   ├── local/
│   └── lan/
├── logs/                            # sinh tự động
└── docs/                            # tài liệu nếu có
```

Các thư mục `shared_data/`, `output/` ở gốc dự án và SQLite của phiên bản trước không còn là nguồn lưu trữ của kiến trúc mới. Nếu còn tồn tại, có thể giữ để tham khảo nhưng không dùng làm minh chứng cho lần chạy mới.

## 11. Xử lý lỗi và dừng hệ thống

| Hiện tượng | Cách kiểm tra và xử lý |
|---|---|
| `ModuleNotFoundError` | Dùng `python -m pip install` với thư viện còn thiếu; kiểm tra đúng interpreter Python trong VS Code. |
| `Address already in use` | Kiểm tra tiến trình Node cũ, tránh chạy trùng ID. Dùng `Get-NetTCPConnection -LocalPort 5001` (đổi cổng tương ứng) để xác định tiến trình đang sử dụng; không dừng tiến trình không liên quan. |
| Không kết nối giữa các laptop | Kiểm tra `ipconfig`, `config_lan.json`, `TOKEN_RING_MODE`, cổng bằng `Test-NetConnection`, Firewall, VPN và AP isolation của Hotspot. |
| Dashboard báo 0/6 | Kiểm tra mode ở Terminal Dashboard, Node đã chạy chưa, IP/cổng và phiên bản `utils/log_viewer.py`; Dashboard mới truy vấn TCP, không cần Heartbeat file hoặc SQLite. |
| Dashboard hiển thị thiếu một lượt Token | Kiểm tra Sequence và Metrics; truy vấn bất đồng bộ có thể bỏ lỡ một lượt. Không sửa thuật toán hoặc giả lập vị trí chỉ để giao diện đẹp hơn. |
| Token không khởi tạo hoặc không phục hồi | Chờ đủ ngưỡng mất Token và ổn định thành viên; kiểm tra Epoch, UUID, log và các Node còn sống. Nếu kéo dài, lưu minh chứng trước khi restart. |
| Không thấy TXT hoặc JSON trích xuất | Kiểm tra `core/data_views.py`, import và luồng Data Views trong `main.py`; xem log `Loi xuat Data Views`; kiểm tra đúng thư mục `runtime/lan/node_X/data/` và quyền ghi. Không xóa `events.json` để xử lý lỗi xuất file. |
| Dữ liệu các Node chưa giống nhau | Chờ các Queue xử lý xong và đồng bộ; kiểm tra TCP, log đồng bộ và Hash đầy đủ. Node Offline chưa thể nhận dữ liệu mới. |
| Không có PDF hoặc PDF không cập nhật | Kiểm tra lệnh đã xử lý, ReportLab, thư mục `runtime/<mode>/node_X/output/`, quyền ghi và thời điểm sửa file. |
| Benchmark chưa có mẫu | Chạy đủ vòng Token, chọn đúng mode, Node và Session; kiểm tra Metrics mới. |
| Cuộn Dashboard không ổn định | Kiểm tra `prompt_toolkit` và Terminal; dùng Page Up/Down hoặc F2 để tạm dừng khi đọc log. |

### Tắt hệ thống

1. Ngừng nhập yêu cầu mới, chờ các Queue về 0 và các thao tác đang xử lý hoàn tất.
2. Chờ dữ liệu đồng bộ, lưu ảnh minh chứng, log và Metrics cần thiết.
3. Dừng Dashboard bằng Q hoặc Ctrl+C.
4. Dừng từng Node bằng Ctrl+C; với Node mô phỏng TREO_CUNG, đóng tiến trình tương ứng nếu không thể thoát bình thường.
5. Kiểm tra không còn Node chạy nền. Không xóa dữ liệu cần dùng cho lần JOIN/kiểm thử tiếp theo.
6. Sau khi không cần LAN nữa, có thể xóa quy tắc Firewall đã tạo, ví dụ trên laptop Node 0 (PowerShell Administrator):

```powershell
Remove-NetFirewallRule -DisplayName "TokenRing LAN Node0"
```

Đổi đúng tên quy tắc trên các laptop khác; không xóa các quy tắc hệ thống không liên quan.

## 12. Quản lý mã nguồn Git

Push mã nguồn, README, cấu hình mẫu, danh sách thư viện và script kiểm thử. Không push các file sinh ra từ lần chạy, dữ liệu cá nhân hoặc môi trường ảo. `config_lan.json` nên giữ địa chỉ mẫu trong repository; khi triển khai, các thành viên thay IP thực tế tại máy mình. Không lưu thông tin bí mật trong file cấu hình.

Các mục cần có trong `.gitignore` (bổ sung vào nội dung hiện tại, không xóa quy tắc hữu ích khác):

```gitignore
runtime/
logs/
shared_data/
output/
benchmark/charts/
__pycache__/
*.pyc
*.log
*.tmp
.venv/
venv/
.env
.env.local
```

Nếu các file phát sinh đã được Git theo dõi từ trước, `.gitignore` không tự bỏ theo dõi. Rà soát bằng:

```powershell
git ls-files runtime logs shared_data output benchmark/charts
git status
```

Chỉ bỏ theo dõi các file sinh tự động đã xác minh, bằng `git rm --cached` (thêm `-r` nếu là thư mục); không xóa dữ liệu đang có trên máy và không bỏ nhầm tài liệu minh chứng được nhóm chủ động lưu.

Quy trình cập nhật nhánh `hoang-lan`:

```powershell
git branch --show-current
git status
git diff --check
git add README.md .gitignore main.py config.py config_lan.json
git add core/ fault_tolerance/ distributed_properties/ applications/ utils/
git add benchmark/benchmark.py benchmark/mutex_proof.py benchmark/stress_test.py
git diff --cached --stat
git diff --cached --check
git status
```

Thêm `requirements.txt` và tài liệu mới nếu đã tạo và cần đưa vào repository. Kiểm tra staging trước khi commit. Sau khi hoàn thành kiểm thử Local và xác nhận đúng nhánh:

```powershell
git commit -m "Hoan thien Token Ring LAN, dong bo du lieu, Data Views va kiem thu"
git push origin hoang-lan
git status
```

Không cần force push. Các thành viên thống nhất cùng commit trước khi thử trên 6 máy thật.

## 13. Phạm vi và giới hạn

- TCP và ACK giúp xác nhận bàn giao nhưng không bảo đảm Token không mất khi tiến trình hoặc kết nối bị lỗi. Timeout có thể nghi ngờ nhầm Node khi mạng chậm.
- Leader Election hiện sử dụng tập thành viên quan sát được, không có quorum cố định. Khi phân hoạch mạng, nhiều nhóm có thể phục hồi Token riêng. Không cam kết Mutual Exclusion tuyệt đối trong mọi trường hợp, cũng không cam kết tự hội tụ với mọi xung đột Epoch/UUID.
- Watchdog kiểm tra giữa các thao tác; riêng tác vụ mô phỏng `TREO` chủ động chờ watchdog hết hạn. Cơ chế này không cưỡng chế ngắt một thao tác bất kỳ đang chạy. `TREO_CUNG` mô phỏng tiến trình Node ngừng phục vụ; chưa thay thế kiểm thử mất điện hoặc mất Wi-Fi trên laptop thật.
- Data Replication hướng đến đồng bộ cuối cùng. Nếu Node hỏng trước khi dữ liệu được sao chép, sự kiện có thể bị mất. Data Views là bản trích xuất cục bộ, có độ trễ và không được coi là dữ liệu gốc.
- Blockchain minh họa liên kết Hash, không có giao thức đồng thuận blockchain riêng hoặc bảo đảm bất biến trước đối tượng có quyền sửa kho dữ liệu.
- Dashboard phản ánh snapshot gần nhất, không phải trạng thái toàn cục nguyên tử. Không dùng giao diện để kết luận tuyệt đối về Token duy nhất hay quan hệ nhân quả.
- Cấu hình hiện tại dành cho 6 Node. Không mặc nhiên suy rộng kết quả sang số Node khác.
- Giao thức TCP hiện phục vụ mạng nội bộ tin cậy, không được xem là hệ thống có xác thực, mã hóa và bảo vệ trước Node độc hại. Không mở các cổng ra Internet.
- `mutex_proof.py` và `stress_test.py` hiện chỉ hỗ trợ kiểm thử tự động Local. Không so sánh trực tiếp đồng hồ monotonic giữa laptop khác nhau.
- Chỉ công bố số liệu thực sự thu thập. Cần kiểm thử hồi quy sau các thay đổi cuối, sau đó kiểm thử LAN trên đủ 6 laptop trước khi kết luận triển khai vật lý thành công.

## 14. Thành viên

**Nhóm:** 4

| STT | Họ và tên | Mã sinh viên |
|---:|---|---|
| 1 | Võ Văn Hoàng | N23DCCN090 |
| 2 | Lưu Gia Huy | N23DCCN094 |
| 3 | Nguyễn Lê Nhựt Hào | N23DCCN086 |
| 4 | Đinh Việt Hoàng | N23DCCN089 |
| 5 | Trần Minh Đức | N23DCCN080 |
| 6 | Nguyễn Đức Tâm | N23DCCN121 |

**Môn học:** Các Hệ Thống Phân Tán  
**Giảng viên hướng dẫn:** Lê Ngọc Bảo
