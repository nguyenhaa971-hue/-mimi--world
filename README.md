# MIMI WORLD

Thành phố 3D có một đội trợ lý AI soạn giáo án. Bạn nói tên bài trong SGK hoặc tên hoạt động, đội viết giáo án Word **trên chính mẫu của bạn**, rồi dừng lại chờ bạn duyệt.

![Thành phố Mimi](docs/thanh-pho.jpg)

| Nhân vật | Việc thật |
|---|---|
| MIMI | Đọc yêu cầu, hỏi lại khi thiếu thông tin, giao việc, bàn giao tệp |
| Thỏ Mây | Tìm bài trong SGK, phân phối chương trình hoặc trên web; soát lại giáo án |
| Mèo Lavender | Dựng kịch bản tiết học: thời gian, hoạt động, câu hỏi |
| Cáo Cam | Đọc mẫu .docx, viết vào đúng từng mục, sửa theo nhận xét |
| Gấu Nâu | Làm phiếu học tập có đáp án |

## Chạy trên máy Windows

1. Cài [Python](https://www.python.org/downloads/) 3.10 trở lên, đánh dấu ô **Add python.exe to PATH**.
2. Trên trang GitHub này bấm **Code**, **Download ZIP**, rồi giải nén.
3. Mở `chay-mimi.bat`. Lần đầu mất vài phút để cài đặt, sau đó trình duyệt tự mở http://127.0.0.1:8000.
4. Tạo tài khoản. Tài khoản này chỉ nằm trên máy bạn.

macOS và Linux: chạy `./chay-mimi.sh`.

**Cập nhật:** đóng cửa sổ đang chạy rồi mở lại `chay-mimi.bat`. Web tự lấy bản mới nhất ở nhánh `main`.

- Tài khoản, key, mẫu, SGK và giáo án nằm trong thư mục `data/`. Cập nhật không thay thư mục này, và chép một bản dữ liệu vào `data/sao-luu/` trước khi chạy bản mới (giữ 2 bản gần nhất).
- Mất mạng thì web mở bản đang có. Bản mới không chạy được thì web tự quay về bản trước.
- Tệp bạn tự sửa trong `backend/` hay `web/` sẽ bị bản mới thay. Bản trước nằm trong `.ban-cu/` tới lần cập nhật sau.
- Không muốn cập nhật: chạy `chay-mimi.bat --khong-cap-nhat`.

## Dùng lần đầu

1. **Cài đặt**: tạo key miễn phí ở [Google AI Studio](https://aistudio.google.com/apikey), dán vào ô API key, bấm **Kiểm tra và lưu**.
2. **Thư viện, Mẫu giáo án**: tải lên một giáo án .docx bạn đã soạn. Có thể tải mỗi khối lớp một mẫu.
3. **Thư viện, SGK và tài liệu**: tải SGK và phân phối chương trình. SGK bản scan phải ghi **Lớp** để đội tự tìm bài theo mục lục.
4. Về **Thành phố**, gõ ví dụ `Soạn bài 19 Tin học 10` rồi bấm **Giao việc**.

Khi SGK là PDF hoặc ảnh, đội cắt bài luyện, đoạn code, sơ đồ từ trang sách rồi dán vào phần Hình thành kiến thức.

Trong lúc làm, các bot diễn lại đúng tiến trình thật: MIMI nhận lệnh rồi đi giao việc, từng bạn làm ở bàn của mình, chạy đi nộp bài, Thỏ Mây soát. Không có lỗi nặng thì cả nhóm được khen; có lỗi nặng thì bị phạt và về sửa. Hoạt cảnh và lời thoại không gọi AI nên không tốn lượt, và không đi vào giáo án.

Chưa có mẫu riêng thì web dùng một mẫu tạm và ghi rõ là mẫu tạm.

## Chi phí và giới hạn

- Phần mềm không tốn phí. AI dùng bậc miễn phí của Gemini hoặc OpenRouter, hoặc [Ollama](https://ollama.com) chạy ngay trên máy.
- Một giáo án thường tốn 3 lượt AI. Lần đầu dùng một mẫu mới hoặc một cuốn SGK bản scan mới tốn thêm mỗi thứ 1 lượt để đọc. Bạn đặt giới hạn lượt mỗi ngày trong Cài đặt. Hết lượt thì việc tạm dừng, bấm **Tiếp tục** để chạy tiếp từ bước dở.
- AI có thể sai. Hãy đọc lại trước khi duyệt.

## Riêng tư

- API key được mã hóa trên máy chủ và không gửi về trình duyệt.
- Họ tên, trường, tổ do chương trình tự điền, không gửi cho AI. Tên người ở phần ký trong mẫu được che trước khi gửi. Việc che dựa trên quy tắc nên có thể sót: đừng tải lên tài liệu có thông tin học sinh.
- Google có thể dùng nội dung gửi ở bậc miễn phí để cải thiện sản phẩm. Muốn không gửi gì ra ngoài thì chọn Ollama và tắt tra web.
- Dữ liệu nằm trong thư mục `data/`, đã được loại khỏi Git. Đừng đưa SGK hay giáo án lên GitHub.

## Đưa lên mạng (không bắt buộc)

GitHub chỉ chứa mã nguồn. Muốn mở web từ máy khác thì cần nơi chạy máy chủ:

1. Tạo dự án miễn phí ở [Supabase](https://supabase.com), bấm **Connect**, sao chép chuỗi **Session pooler**.
2. Ở [Render](https://render.com) chọn **New, Blueprint** và trỏ tới repo này. Điền `DATABASE_URL` là chuỗi ở bước 1, `MIMI_SETUP_CODE` là một mã bí mật bạn tự đặt.
3. Mở web, nhập mã đó để tạo tài khoản.

Giữ lại giá trị `MIMI_SECRET` Render tạo ra: mất nó thì phải dán lại API key. Gói miễn phí của Render ngủ khi không dùng nên lần mở đầu chậm, và ít bộ nhớ nên sách scan lớn có thể không chạy được. Cách này chưa được chạy thử trên Render thật.

## Dành cho người phát triển

```
khoi-dong.py        mở web và tự cập nhật; thư mục có .git thì không tự cập nhật
backend/app/        FastAPI: main (API), workflow (điều phối), agents (câu lệnh cho AI),
                    ai (Gemini, OpenRouter, Ollama), docx_engine (điền mẫu Word), sources (đọc SGK)
backend/app/skills/ kỹ năng soạn giáo án, viết bằng tiếng Việt, sửa trực tiếp được
backend/static/     giao diện đã dựng sẵn, để người dùng không cần cài Node
web/                mã nguồn giao diện: React, Three.js
```

```sh
pip install -r backend/requirements-dev.txt && python -m pytest backend/tests
cd web && npm ci && npm run build     # dựng lại backend/static
npm run dev                           # cần máy chủ đang chạy ở cổng 8000
```

Kiểm thử dùng một máy chủ AI giả, không tốn lượt và không gọi ra ngoài. Chỉ chạy một tiến trình máy chủ, vì hàng đợi công việc nằm trong tiến trình đó.

## Chưa có trong bản này

Slide PPTX và Web Slides, dự án, ghi chú, thông báo, bộ nhớ dài hạn, tạo ảnh. Đây là các bước sau của kế hoạch MIMI WORLD.
