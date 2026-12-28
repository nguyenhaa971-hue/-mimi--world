# MIMI WORLD

Thành phố 3D có một đội trợ lý AI cho giáo viên. Bạn trò chuyện với MIMI, đội soạn giáo án Word **trên chính mẫu của bạn**, làm đề cương, ma trận, đề kiểm tra và trộn đề, rồi dừng lại chờ bạn duyệt.

![Thành phố Mimi](docs/thanh-pho.jpg)

| Nhân vật | Việc thật |
|---|---|
| MIMI | Trò chuyện, đọc yêu cầu, hỏi lại khi thiếu thông tin, giao việc, bàn giao tệp |
| Thỏ Mây | Tìm bài trong SGK, phân phối chương trình hoặc trên web; đọc ma trận; soát lại giáo án và từng câu hỏi |
| Mèo Lavender | Dựng kịch bản tiết học: thời gian, hoạt động, câu hỏi; viết câu hỏi cho đề và đề cương |
| Cáo Cam | Đọc mẫu .docx, viết vào đúng từng mục, sửa theo nhận xét; trình bày đề gốc |
| Gấu Nâu | Làm phiếu học tập có đáp án; trộn mã đề và lập bảng đáp án |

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
3. **Thư viện, SGK và tài liệu**: tải SGK và phân phối chương trình. Nên ghi **Lớp** cho SGK bản scan; bỏ trống thì đội đoán theo tên tệp, rồi theo bìa sách.
4. Về **Thành phố**, nhắn MIMI như nói chuyện thường ngày, ví dụ `Soạn bài 19 Tin học 10`. MIMI nhớ các câu trước, nên bạn có thể nhắn từng mẩu và kẹp tệp ngay trong khung chat.

**Mỗi môn một bộ riêng.** Đầu trang **Thư viện** có hàng chọn môn: mỗi môn có mẫu giáo án, SGK, đề kiểm tra, bộ sách và cách dạy của riêng mình. Tệp ghi rõ môn trong tên thì được xếp vào môn đó; xếp nhầm thì chọn lại môn ngay ở dòng tệp. Môn đang chọn (cũng đổi được dưới khung chat) dùng cho lời nhắn không nói môn; nhắn `soạn bài 5 Toán 7` thì đội theo môn Toán. Môn chưa có mẫu thì MIMI hỏi bạn muốn mượn thể thức mẫu môn khác hay dùng mẫu tạm. Khi nâng cấp từ bản cũ, tệp chưa ghi môn được xếp vào Tin học.

Khi SGK là PDF hoặc ảnh, đội cắt bài luyện, đoạn code, sơ đồ từ trang sách rồi dán vào phần Hình thành kiến thức.

**MIMI hỏi trước, không tự bịa.** Thư viện chưa có SGK, ma trận hay phụ lục cần dùng, hoặc đề cương thiếu câu, thì đội dừng lại, nói rõ đang thiếu gì và đưa sẵn vài nút trả lời. Bấm nút hoặc gõ ý của bạn, đội làm tiếp từ chỗ đang dở. Đội đang xin SGK thì kẹp thẳng sách vào khung chat cũng được. Chỉ nói `bài 19` mà không mở được SGK thì MIMI hỏi tên bài, không tự đoán.

**Nhiều phiên trò chuyện.** Trong khung chat, bấm "Phiên mới" để nói chuyện khác, "Lịch sử" để mở lại, đổi tên hay xóa phiên cũ. Xóa phiên không xóa công việc và tệp. Mỗi phiên chỉ gửi cho AI lời trong phiên đó.

**Trả lời và đính chính như nói thường.** Quên nói lớp thì MIMI tra mục lục SGK trong Thư viện, không chắc mới hỏi. MIMI hiểu nhầm thì nhắn `nó nằm ở tin học lớp 10 nha` hay `bài 21 cơ mà`, đội làm lại đúng việc đó.

**Sổ ghi nhớ.** Khi bạn dặn dò, đính chính hay yêu cầu sửa, MIMI rút ra điều cần nhớ, báo "Đã ghi nhớ" và dùng cho mọi phiên, mọi việc sau. Mục **Ghi nhớ** cho xem, sửa, xóa, tự ghi thêm. Việc rút ghi nhớ nằm trong lượt AI sẵn có nên không tốn thêm lượt. Nội dung tài liệu đọc tại máy không bao giờ vào sổ.

**Thưởng phạt.** Ở Thành phố, bấm "Thưởng cá" để cả năm bạn cùng ăn, hoặc "Cầm roi" rồi bấm vào bạn làm sai. Quất xong, MIMI hỏi cần sửa gì; tin bạn nhắn tiếp theo thành yêu cầu sửa và ra bản mới. Thưởng phạt không gọi AI và không tự duyệt bài.

Trong lúc làm, các bot diễn lại đúng tiến trình thật: MIMI nhận lệnh rồi đi giao việc, từng bạn làm ở bàn của mình, chạy đi nộp bài, Thỏ Mây soát. Không có lỗi nặng thì cả nhóm được khen; có lỗi nặng thì bị phạt và về sửa. Hoạt cảnh và lời thoại không gọi AI nên không tốn lượt, và không đi vào giáo án.

Thư viện chưa có mẫu nào thì web dùng một mẫu tạm và ghi rõ là mẫu tạm.

## Đối chiếu với mẫu trước khi xuất tệp

- Lần đầu gặp một mẫu, đội đọc trọn mẫu và rút ra bộ quy tắc cách viết. Bộ quy tắc nằm ở **Thư viện**, dưới tên mẫu: bạn đọc, sửa, thêm hoặc bớt được. Nhắn "từ nay…" khi yêu cầu sửa thì câu đó được ghi vào bộ quy tắc.
- Máy tự đo phần đo được: đề mục, bảng, phông, lề, tên bốn bước, kí hiệu đầu dòng, dấu "?" đầu câu hỏi, mã năng lực số. Phần này không tốn lượt AI.
- Thỏ Mây soát kiến thức và từng quy tắc cách viết. Có lỗi thì đội sửa rồi đối chiếu lại, tối đa 3 vòng. Vẫn còn lỗi thì MIMI hỏi bạn, không lặng lẽ xuất tệp.
- Trang công việc ghi từng điều đã đối chiếu và kết quả. Với đề thi, câu vừa sửa được giải lại trước khi xuất.
- Đề của kì đang ra, hoặc đề mẫu chưa rõ kì, không gửi cho AI để học cách ra câu: máy chỉ đọc thể thức.

## Ra đề và trộn đề

1. **Thư viện, Đề thi và kiểm tra**: tải lên ma trận, đề đã làm, đề cương, quy định của trường (tệp .docx; tệp .doc thì mở bằng Word rồi lưu lại). Máy tự nhận loại, lớp và kì; nhận nhầm thì bạn chọn lại ngay ở dòng đó.
2. Nhắn MIMI, ví dụ `Làm 2 đề gốc cuối kì 1 Tin học lớp 6, trộn thành 8 mã đề`.

- Có ma trận đúng lớp và kì thì đội ra câu hỏi theo từng ô của ma trận đó. Chưa có, ví dụ học kì 2, thì đội tự lập từ phân phối chương trình, theo cơ cấu của ma trận bạn đã tải.
- Đề gốc trình bày theo đề mẫu của bạn. Mỗi đề gốc có mã đề và hướng dẫn chấm riêng, tải từng tệp hoặc tải cả bộ .zip.
- Trộn đề do máy làm, không tốn lượt AI: đảo câu và đảo phương án, rồi đối chiếu lại từng đáp án với đề gốc. Không muốn đảo A, B, C, D thì nhắn `đừng đảo phương án`.
- Muốn lấy chính câu trong đề cương thì nhắn `lấy câu hỏi trong đề cương của mình`. Chương trình chép nguyên văn câu của đề cương vào đúng bài, đúng dạng của ma trận; AI chỉ xếp bài, mức độ và giải đáp án. Thiếu câu thì mỗi dạng của mỗi bài dùng chung tối đa 1 câu giữa các đề, chỗ còn thiếu được liệt kê rõ.
- Bộ đề có sẵn bìa. Tải phụ lục của trường có mẫu bìa lên Thư viện thì bìa làm theo mẫu đó.
- Cần sửa thì nhắn trong khung chat hoặc ở trang công việc. Mỗi lần sửa ra một bản riêng (bản 2, bản 3…), bản cũ vẫn mở lại được. Không sửa được thì web nói lý do và không tạo bản mới.
- Bản giao sai từ gốc thì nhắn `làm lại đi`, `sai bài rồi`, hoặc nói lại tên bài: `bài 19: câu lệnh rẽ nhánh if mà`. Đội đọc lại mọi lời dặn, rà lỗi bản cũ rồi soạn lại từ bước mở sách, không vá vào bản cũ. Slide sửa xong còn được đọc lại xem đủ lời dặn chưa; thiếu thì sửa thêm một lượt, vẫn thiếu thì nói rõ.
- Đã có đề gốc sẵn thì kẹp tệp vào khung chat và nhắn `trộn thành 8 mã`. Tệp cần có bảng đáp án.

## Làm slide bài giảng

Nhắn `làm slide bài 19 tin học 10`, thêm số slide nếu muốn (`làm 25 slide bài 19 tin học 10`), hoặc `soạn giáo án và slide bài 19 tin học 10` để làm cả hai.

- Thỏ Mây mở đúng trang SGK, Mèo Lavender chia bài thành từng slide, Gấu Nâu lo hình và bố cục, Thỏ Mây đối chiếu lại với sách, MIMI kiểm lần cuối rồi mới xuất tệp.
- Bài tập, câu hỏi về code, nhiệm vụ và phần Hướng dẫn được cắt nguyên từ trang SGK dán vào slide, chữ chìm của sách được xóa cho dễ đọc. Muốn thêm thì nhắn `cắt thêm câu 2 phần Luyện tập trong SGK`.
- Màu và kiểu trình bày theo lời bạn: `làm slide bài 20 tin học 10 màu cam, phong cách sổ tay`. Có 11 màu (xanh dương, cam, xanh lá, xanh ngọc, xanh da trời, tím, hồng, đỏ, vàng, nâu, xám đen), phối được hai màu (`màu hồng phối tím`), và 8 kiểu, mỗi kiểu một bố cục và cách trang trí riêng (khung góc, thẻ bo tròn, sổ tay, tối giản, cửa sổ công nghệ, mảng màu lớn, truyện tranh, ô lưới). Không dặn thì MIMI chọn khác các bộ gần đây. Muốn cố định, nhắn `từ nay slide dùng màu cam`.
- Bộ đã xong mà muốn đổi màu, kiểu thì nhắn `đổi màu cam`: ra bản mới sau vài giây, nội dung giữ nguyên, không tốn lượt AI. Muốn sắp xếp, trang trí khác hẳn thì nhắn `đổi bố cục khác`. Muốn soạn mới từ đầu thì nhắn `làm lại slide bài 20`: MIMI viết bộ mới, bộ cũ vẫn còn. Trước khi giao, máy đo màu thật trong tệp PowerPoint so với màu bạn dặn.
- Trang **Kho slide**: tự pha bộ màu, đặt tên, xem thử trên slide mẫu rồi gọi tên trong tin nhắn (`đổi sang bộ màu Hoàng hôn`). Màu quá nhạt được làm đậm cho dễ đọc.
- **Theo tệp PowerPoint của bạn**: tải lên trang Kho slide một bộ slide đã làm (khổ 16:9, từ 3 slide, có chữ gõ thật). Máy đọc nền, khung, họa tiết, màu, chỗ đặt tiêu đề và nội dung của từng slide thành một kiểu riêng; chữ, code, ảnh chụp bài của tệp không được mang theo (hình có chữ được nhận ra bằng bộ đọc chữ trên máy). Nhắn `làm theo mẫu <tên tệp>` hoặc `theo bố cục của tệp mình tải lên`; không dặn thì MIMI dùng xen kẽ với các kiểu có sẵn. Không tốn lượt AI, tệp nằm trong `data/`.
- **Kho hình** cũng ở trang đó: tải tệp PowerPoint hoặc ảnh lên, máy tách từng hình. Mỗi bộ slide dùng một nhóm robot, đồ vật chỉ hiện khi bài nhắc tới, màu hình đổi theo màu slide. Nhắn `đổi robot khác`, `slide 5 dùng hình Con chip SOC` để tự chọn, không tốn lượt AI. Hình nằm trong `data/`, không lên GitHub.
- Đã có giáo án của bài đó thì slide đi theo đúng kịch bản của giáo án.
- **Hiệu ứng**: MIMI tự đặt ở những slide cần, không phải slide nào cũng có. Morph khi slide sau phát triển từ slide trước (điền nốt sơ đồ, chạy tiếp đoạn code), đẩy trang khi sang phần mới, bấm để hiện kết quả sau khi học sinh đã đoán, hiện từng bước, từng ý. Ghi chú của slide nhắc phải bấm mấy lần. Nhắn `bớt hiệu ứng`, `thêm hiệu ứng`, `bỏ hiệu ứng`, `chỉ dùng hiệu ứng chuyển slide`, `slide 5 dùng morph`, `bỏ hiệu ứng ở slide 7` để đổi, không tốn lượt AI. Morph cần PowerPoint 2019 hoặc 365, bản cũ hơn thấy mờ dần.
- **Hoạt cảnh**: trang Hoạt cảnh có 65 slide hiệu ứng cho Tin học 10 (Bài 17 đến 32) và 15 slide cho Tin học 11 (Bài 13 Cơ sở dữ liệu quan hệ, Bài 14 SQL), chia theo lớp rồi theo bài, xem thử và tải PowerPoint ngay tại đó. Bấm tới đâu máy chạy tới dòng code đó. Làm slide đúng bài trong Kho thì MIMI tự chèn tối đa 3 hoạt cảnh sau slide giảng điều đó, trừ khi bạn đã dặn số slide; nhắn `thêm hoạt cảnh`, `bỏ hoạt cảnh ở slide 12` để đổi, không tốn lượt AI.
- Tệp PowerPoint 16:9 sửa được: chữ, bảng, khối sơ đồ, mũi tên và hình là đối tượng riêng, phông Quicksand nhúng sẵn. Đáp án và lời dẫn nằm trong ghi chú của giáo viên.
- Xem trước và bấm **Trình chiếu** ngay trên web: phím mũi tên để chuyển, Esc để thoát.
- Trước khi giao, máy kiểm chữ tràn, hình đè, code sai cú pháp, câu hỏi lộ đáp án, sơ đồ thiếu nhánh Đúng/Sai. Chỗ nào còn vướng thì ghi rõ ở mục **Trước khi duyệt**.

Phong cách nằm trong `backend/app/skills/slide.md` (cách dẫn dắt) và `backend/app/slide_layout.py` (phông, bố cục), `backend/app/slide_style.py` (bảng màu, đọc lời dặn về màu).

## Công cụ theo môn

Khi soạn giáo án hay làm slide, MIMI tự dùng công cụ hợp với môn:

- **Toán, Lý, Hóa, Sinh, KHTN**: công thức và đồ thị là đối tượng thật của Word, PowerPoint, bấm vào sửa được.
- **Lịch sử, Địa lí**: bản đồ Việt Nam (34 tỉnh hoặc 63 tỉnh trước 7/2025), các châu lục, thế giới; dòng thời gian; biểu đồ số liệu cho Địa lí.
- **Tiếng Anh**: bài nghe nhiều giọng, thu thành mp3 ngay trên máy. Lần đầu tải bộ giọng khoảng 100 MB, sau đó dùng được cả khi không có mạng.

Môn khác cần thì nhắn thêm, ví dụ `soạn bài 5 Ngữ văn 8, có dòng thời gian`; không cần thì nhắn `không cần đồ thị`. Có bài rồi vẫn nhắn `đổi đồ thị thành y = x^3 - 3x`, `bỏ bản đồ` được.

Trang **Công cụ** để tự làm từng món rồi tải Word, PowerPoint, mp3, không tốn lượt AI.

Hình do máy tính và vẽ từ số liệu, tên địa danh, lời thoại, không do AI vẽ. Biểu đồ số liệu không có nguồn, địa danh máy không biết thì MIMI báo lại chứ không đặt bừa. Bạn vẫn cần đối chiếu số liệu và mốc thời gian với SGK.

## Chuyển ảnh chụp và PDF thành Word

Kẹp, dán (Ctrl+V) hoặc kéo thả ảnh, PDF vào khung chat rồi nhắn `chuyển sang word`. Muốn lấy vài trang của PDF thì nhắn `chuyển trang 3 đến 7 sang word`.

- **PDF có sẵn chữ** (xuất từ Word): máy lấy chữ thẳng từ tệp, không tốn lượt AI, rồi đếm lại đủ từng kí tự. Bảng, bảng lồng, hình, cột, phông, cỡ chữ, lề được giữ theo bản PDF.
- **Ảnh chụp và PDF scan** được đọc ngay trên máy bạn bằng Tesseract, miễn phí, không trang nào và không chữ nào gửi cho AI. Lần đầu dùng, máy tải khoảng 13 MB dữ liệu chữ tiếng Việt về rồi giữ lại; lượt tải đó không gửi gì đi. Nếu máy không đọc được, MIMI báo lại chứ không tự chuyển sang AI.
- **Độ chính xác khi đọc tại máy.** Trên 7 trang scan giả lập (1.927 từ), máy đọc đúng khoảng 94% số từ ở 200 dpi và 92% ở 150 dpi. Chữ chưa chắc được tô vàng (khoảng 13 đến 15% số từ); chữ sai mà không được tô còn dưới 1 từ trong 1.000. Hay sai nhất là đoạn code, dấu hỏi và dấu sắc trên chữ ê (biểu, kiểm). Số mũ và công thức chưa nhận được. Trang quá mờ thì máy từ chối.
- **Muốn chính xác hơn** với tài liệu không cần giữ kín, nhắn `dùng AI chuyển sang word`. Khi đó ảnh được gửi cho dịch vụ AI: Cáo Cam chép nguyên văn, Thỏ Mây dò lại từng chữ với ảnh.
- **Tệp giữ kín.** Tệp đọc tại máy được ghi "Giữ kín trên máy" trong Thư viện, các việc khác không lấy dùng và tin nhắn về nó không gửi cho AI. Sửa bản này bằng câu đơn giản: `sửa Lan thành Loan`, `cỡ chữ 13`. Bấm **Cho AI đọc** trong Thư viện nếu muốn bỏ chế độ này.
- **Không đoán.** Chỗ mờ, lóa, khuất được liệt kê theo số để bạn trả lời, ví dụ `1. Hà Nội; 2. đúng`. Chỗ bạn để trống được tô vàng trong tệp.
- **Thể thức.** Văn bản hành chính dàn theo Nghị định 30/2020/NĐ-CP. Giáo án và đề kiểm tra theo khổ giấy, phông, cỡ chữ, lề của mẫu bạn đã tải lên Thư viện; kẹp thêm một tệp Word thì theo tệp đó. Thiếu số hiệu, nơi nhận hay người ký thì đội chỉ báo, không tự thêm.
- Con dấu và chữ kí tay không được chép. Khung viền trang trí của bìa PDF không được giữ.
- Mỗi lần tối đa 60 trang ảnh hoặc bản scan khi đọc tại máy, 20 trang khi dùng AI, 150 trang PDF có chữ. Ảnh HEIC của iPhone cần đổi sang JPG trước nếu trình duyệt không mở được.

## Chi phí và giới hạn

- Phần mềm không tốn phí. AI dùng bậc miễn phí của Gemini hoặc OpenRouter, hoặc [Ollama](https://ollama.com) chạy ngay trên máy.
- Một bộ đề tốn khoảng 2 lượt khi có sẵn ma trận, 3 lượt khi đội phải tự lập. Một tin nhắn trò chuyện tốn 1 lượt ngắn; câu giao việc rõ ràng thì không tốn.
- Một bộ slide thường tốn 2 lượt AI, thêm 1 lượt nếu máy còn thấy lỗi phải sửa. Mỗi lần yêu cầu sửa slide tốn 1 đến 2 lượt.
- Chuyển ảnh, bản scan hoặc PDF có chữ sang Word không tốn lượt AI nào. Chỉ khi bạn nhắn `dùng AI` thì tốn 2 lượt cho mỗi 5 trang.
- Một giáo án thường tốn 3 lượt AI. Lần đầu dùng một mẫu mới hoặc một cuốn SGK bản scan mới tốn thêm để đọc: 2 lượt cho mẫu; mục lục sách thì máy tự đọc, máy đọc không ra mới tốn 1 đến 2 lượt. Mỗi vòng sửa lỗi hoặc mỗi lần bạn yêu cầu sửa tốn thêm 1 lượt đối chiếu lại. Bạn đặt giới hạn lượt mỗi ngày trong Cài đặt. Hết lượt thì việc tạm dừng, bấm **Tiếp tục** để chạy tiếp từ bước dở.
- AI có thể sai. Hãy đọc lại trước khi duyệt.

## Riêng tư

- API key được mã hóa trên máy chủ và không gửi về trình duyệt.
- Họ tên, trường, tổ do chương trình tự điền, không gửi cho AI. Tên người ở phần ký trong mẫu được che trước khi gửi. Việc che dựa trên quy tắc nên có thể sót: đừng tải lên tài liệu có thông tin học sinh.
- Google có thể dùng nội dung gửi ở bậc miễn phí để cải thiện sản phẩm. Muốn không gửi gì ra ngoài thì chọn Ollama và tắt tra web.
- Ảnh, bản scan và PDF cần chuyển sang Word được xử lí ngay trên máy, không gửi đi đâu. Chỉ khi bạn nhắn `dùng AI` thì chúng mới được gửi nguyên cho dịch vụ AI, kể cả tên người trong đó.
- Nội dung đề kiểm tra do AI viết cũng đi qua dịch vụ đó. Đề cần giữ bí mật tuyệt đối thì dùng Ollama.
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
                    ai (Gemini, OpenRouter, Ollama), chat (trò chuyện), exam_flow, exam_docx, exam_mix (ra đề, trộn đề), docx_engine (điền mẫu Word), anh_flow, anh_docx, pdf_blocks, may_doc (ảnh và PDF thành Word, đọc chữ tại máy), sources (đọc SGK)
backend/app/skills/ kỹ năng soạn giáo án, viết bằng tiếng Việt, sửa trực tiếp được; skills/mon/ là gợi ý cách dạy từng môn
backend/app/cong_cu/    công cụ theo môn: công thức, biểu đồ, bản đồ, dòng thời gian, bài nghe; bản đồ dựng bằng backend/scripts/make_maps.py
backend/app/mon_hoc.py  danh sách môn dùng chung và cách nhận ra môn trong câu, trong tên tệp
backend/static/     giao diện đã dựng sẵn, để người dùng không cần cài Node
web/                mã nguồn giao diện: React, Three.js
```

```sh
pip install -r backend/requirements-dev.txt && python -m pytest backend/tests
cd web && npm ci && npm run build     # dựng lại backend/static
npm run dev                           # cần máy chủ đang chạy ở cổng 8000
```

Kiểm thử dùng một máy chủ AI giả, không tốn lượt và không gọi ra ngoài. Chỉ chạy một tiến trình máy chủ, vì hàng đợi công việc nằm trong tiến trình đó.

Robot trong slide do dự án tự dựng bằng three.js: `web/robot/robot.js` là mô hình, `web/robot/ve.mjs` vẽ ra các tư thế trong `backend/app/slide_assets`. Phông Quicksand (giấy phép OFL) được chuyển sang dạng nhúng bằng `backend/scripts/make_slide_font.py`. Xem trước trên web và tệp PowerPoint cùng vẽ từ một danh sách khối của `slide_layout.compose`.

Hiệu ứng của bộ slide: `backend/app/slide_hieu_ung.py` chọn chỗ đặt, hạn mức và hiểu lời nhắn; `slide_pptx.py` ghi vào tệp; `web/src/Slides.tsx` diễn lại khi trình chiếu trên web.

Hoạt cảnh: danh mục từng bài ở `backend/app/hoat_canh_bai.py` (mỗi cảnh chỉ là một đoạn code kèm kiểu cảnh), `dien_code.py` chạy code từng bước không dùng exec, `hoat_canh.py` dựng hình và hiệu ứng, `hoat_canh_sql.py` dựng cảnh bảng dữ liệu và SQL (câu truy vấn chạy thật bằng sqlite3, tốc độ ở `BAY`, `SOI`), `hoat_canh_ghep.py` chèn vào bộ slide. Mảnh 3D vẽ bằng `web/robot/ve_canh.mjs`. Thêm lớp mới thì thêm một mục vào `KHO`.

## Chưa có trong bản này

Dự án, ghi chú, thông báo, bộ nhớ dài hạn, tạo ảnh. Đây là các bước sau của kế hoạch MIMI WORLD.
