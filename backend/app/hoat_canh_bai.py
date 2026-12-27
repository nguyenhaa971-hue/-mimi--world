"""Kho hoạt cảnh, chia theo lớp rồi theo bài. Muốn thêm cảnh: thêm một dòng ở đây, hoat_canh.py tự chạy code và dựng cảnh.

Mỗi cảnh: ma (không đổi, vì bộ slide đã làm ghi lại mã này), kieu (hop, re, vong, day, ham, bang), ten, y (ý chính), code,
  nhap: chữ học sinh gõ cho input(); danh sách trong danh sách là chạy nhiều lần
  chi: chỉ hiện các biến này; day: tên danh sách, xâu xếp thành hàng khối; cot, dung_o: cột và dòng đặt điểm dừng của bảng theo dõi
  loi: lời giải thích soạn riêng cho một dòng code, {x} là giá trị của x lúc đó
  bang: các bảng dữ liệu {tên: (các trường, các hàng)}, cho cảnh cơ sở dữ liệu và SQL (hoat_canh_sql.py). Cảnh khái niệm thì code là các ý ở cột trái
  hoi, dap: câu hỏi gợi ý và trả lời, nằm trong ghi chú của giáo viên
"""
from __future__ import annotations

from .bang_mau import BAN_NHAC, CA_SI, NHAC_SI


def _canh(ma, kieu, ten, y, code, **more) -> dict:
    return {"ma": ma, "kieu": kieu, "ten": ten, "y": y, "code": code.strip("\n"), **more}


LOP_10 = {
    17: ("Biến và lệnh gán", [
        _canh("10-17-bien", "hop", "Biến là chiếc hộp có tên", "Lệnh gán cất giá trị vào hộp.", """
n = 5
n = n + 3
print(n)""", hoi="Sau dòng 2, trong hộp n còn số 5 không? Vì sao?", dap="Không. Python lấy 5 ra cộng 3 được 8 rồi cất 8 vào hộp, số 5 mất đi."),
        _canh("10-17-tinh-lai", "hop", "Giá trị của biến thay đổi", "Tính vế phải trước, cất vào vế trái sau.", """
x = 10
y = x**2 - 1
x = x//2 + y""", hoi="Dòng 3 dùng x cũ hay x mới để tính?", dap="Dùng x cũ là 10: 10//2 + 99 = 104, rồi mới cất 104 vào x."),
        _canh("10-17-doi-cho", "hop", "Gán đồng thời để đổi chỗ", "Hai giá trị được cất cùng một lúc.", """
x, y = 10, 7
x, y = y, x""", hoi="Nếu viết x = y rồi y = x ở hai dòng thì có đổi chỗ được không?", dap="Không. Sau x = y thì số 10 đã mất, cả hai biến đều bằng 7."),
        _canh("10-17-thu-tu", "hop", "Phép tính nào làm trước?", "Lũy thừa, rồi nhân chia, sau cùng là cộng trừ.", """
x = 3/2 + 4*2**4 - 5//2**2
print(x)""", loi={1: "Lũy thừa `**` trước, rồi `*  /  //` từ trái sang phải, cuối cùng `+` và `-`. Kết quả {x}."}, hoi="Phép tính nào được làm đầu tiên?", dap="2**4 và 2**2, vì lũy thừa có ưu tiên cao nhất."),
        _canh("10-17-chia-nguyen", "hop", "Thương nguyên // và số dư %", "Đổi 200 giây ra phút và giây.", """
ss = 200
phut = ss // 60
giay = ss % 60
print(phut, "phút", giay, "giây")""", hoi="200 giây có mấy phút tròn, còn dư mấy giây?", dap="3 phút là 180 giây, còn dư 20 giây."),
        _canh("10-17-xau", "hop", "Cộng và nhân với xâu", "Dấu + nối hai xâu, dấu * lặp lại xâu.", """
s1 = "Hà Nội"
s2 = "Việt Nam"
print(s1 + s2)
print("123" * 5)""", loi={3: "`+` nối hai xâu liền nhau, Python không tự thêm dấu cách.", 4: "`* 5` lặp xâu gốc 5 lần."}, hoi="\"10\" * 3 cho kết quả 30 hay 101010?", dap="101010, vì \"10\" là xâu nên được lặp 3 lần."),
        _canh("10-17-tu-khoa", "hop", "Không đặt tên biến trùng từ khóa", "Từ khóa đã có việc riêng của nó.", """
if = 12""", loi={1: "[-SyntaxError-]. `if` là từ khóa của Python nên không dùng làm tên biến được."}, hoi="Đổi tên thế nào để hết lỗi?", dap="Đặt tên khác không trùng từ khóa, ví dụ a = 12."),
    ]),
    18: ("Các lệnh vào ra đơn giản", [
        _canh("10-18-input", "hop", "input() luôn cho một xâu", "Gõ số nhưng Python nhận được chữ.", """
s = input("Nhập một số: ")
print(s * 2)""", nhap=["12"], hoi="Gõ 12 thì màn hình in 24 hay 1212?", dap="1212, vì s là xâu \"12\", nhân 2 là lặp hai lần."),
        _canh("10-18-int", "hop", "Đổi xâu thành số bằng int()", "Có int() thì mới tính toán được.", """
n = int(input("Nhập số: "))
print(n * 2)""", nhap=["12"], hoi="Lần này màn hình in gì?", dap="24, vì int() đã đổi xâu \"12\" thành số 12."),
        _canh("10-18-kieu", "hop", "Mỗi giá trị có một kiểu", "Lệnh type() cho biết kiểu dữ liệu.", """
n, x, s = 10, 1.8, "One"
print(type(n))
print(type(x))
print(type(s))""", loi={2: "{n} là số nguyên, kiểu `int`.", 3: "{x} là số thực, kiểu `float`.", 4: "{s} là xâu kí tự, kiểu `str`."}, hoi="type(\"10\") là gì?", dap="str, vì có dấu nháy là xâu."),
        _canh("10-18-tong", "hop", "Nhập ba số, in ra tổng", "Mỗi lần nhập là một lần đổi kiểu.", """
m = int(input("Nhập m: "))
n = int(input("Nhập n: "))
p = int(input("Nhập p: "))
print("Tổng là", m + n + p)""", nhap=["4", "7", "9"], hoi="Bỏ int() ở cả ba dòng thì in ra gì?", dap="479, vì ba xâu được nối lại."),
        _canh("10-18-loi-int", "hop", "int() không tính hộ phép cộng", "Xâu là biểu thức thì int() báo lỗi.", """
print(int("123"))
print(int("12+45"))""", loi={2: "[-ValueError-]. `int()` chỉ đổi xâu ghi sẵn một số nguyên, không tính biểu thức."}, hoi="int(\"12.0\") có báo lỗi không?", dap="Có, vì \"12.0\" không phải xâu ghi số nguyên. Dùng float(\"12.0\")."),
    ]),
    19: ("Câu lệnh rẽ nhánh if", [
        _canh("10-19-bieu-thuc", "hop", "Biểu thức lôgic: Đúng hay Sai", "Kết quả chỉ là True hoặc False.", """
x, y, z = 10, 5, 9
b = x < 11 and z > 5
c = x > 15 or y < 9
a = not b""", loi={2: "`and` chỉ đúng khi cả hai vế cùng đúng, nên b là {b}.", 3: "`or` đúng khi có ít nhất một vế đúng, nên c là {c}.", 4: "`not` đảo ngược giá trị của b, nên a là {a}."}, hoi="Khi nào phép and cho kết quả True?", dap="Khi cả hai vế đều True."),
        _canh("10-19-if", "re", "if: chỉ làm khi điều kiện đúng", "Sai thì bỏ qua khối lệnh.", """
n = int(input("Nhập n: "))
if n > 0:
    print("n lớn hơn 0")""", nhap=[["5"], ["-3"]], hoi="Nhập -3 thì màn hình có in gì không?", dap="Không, vì -3 > 0 là sai nên khối lệnh bị bỏ qua."),
        _canh("10-19-if-else", "re", "if … else: số chẵn hay số lẻ", "Đúng đi một đường, sai đi đường kia.", """
n = int(input("Nhập n: "))
if n % 2 == 0:
    print("Số chẵn")
else:
    print("Số lẻ")""", nhap=[["8"], ["7"]], hoi="Có khi nào cả hai lệnh print cùng chạy không?", dap="Không. Mỗi lần chỉ đi một nhánh."),
        _canh("10-19-hieu", "re", "Giá trị tuyệt đối của hiệu", "Lấy số lớn trừ số bé.", """
a, b = 3, 8
if a > b:
    print(a - b)
else:
    print(b - a)""", hoi="Với a = 8, b = 3 thì robot đi đường nào?", dap="Đường Đúng, in ra 5."),
    ]),
    20: ("Câu lệnh lặp for", [
        _canh("10-20-for", "vong", "for lặp với số lần biết trước", "range(4) cho 4 giá trị: 0, 1, 2, 3.", """
for k in range(4):
    print("Lượt", k)
print("Hết!")""", hoi="range(4) có cho giá trị 4 không?", dap="Không, giá trị cuối là 3."),
        _canh("10-20-tong", "vong", "Cộng dồn trong vòng lặp", "S giữ tổng, k chạy qua từng số.", """
S = 0
for k in range(5):
    S = S + k
print(S)""", hoi="Vì sao phải có S = 0 trước vòng lặp?", dap="Để S có giá trị ban đầu, nếu không S + k sẽ báo lỗi NameError."),
        _canh("10-20-chan", "vong", "if nằm trong for", "Chỉ cộng những số chẵn.", """
S = 0
for k in range(5):
    if k % 2 == 0:
        S = S + k
print(S)""", hoi="Lượt nào S không đổi?", dap="Lượt k = 1 và k = 3, vì điều kiện sai."),
        _canh("10-20-range", "vong", "range(start, stop)", "Bắt đầu từ start, dừng trước stop.", """
for k in range(3, 7):
    print(k, end=" ")""", hoi="Muốn in đến số 7 thì sửa thế nào?", dap="Viết range(3, 8)."),
    ]),
    21: ("Câu lệnh lặp while", [
        _canh("10-21-while", "vong", "Vòng lặp while", "Còn đúng thì còn lặp, sai thì dừng.", """
i = 1
while i <= 3:
    print("Xin chào", i)
    i = i + 1
print("Hết!")""", hoi="Nếu bỏ dòng i = i + 1 thì chuyện gì xảy ra?", dap="i luôn bằng 1, điều kiện luôn đúng, robot chạy vòng mãi, gọi là lặp vô hạn."),
        _canh("10-21-tong", "vong", "while không biết trước số lần", "k tăng 7 mỗi lượt, tới khi không còn nhỏ hơn 20.", """
S = 0
k = 1
while k < 20:
    S = S + k
    k = k + 7
print(S)""", hoi="Thân vòng lặp chạy mấy lượt? Vì sao phải chạy thử mới biết?", dap="3 lượt với k = 1, 8, 15. Số lượt phụ thuộc điều kiện và cách k thay đổi."),
        _canh("10-21-day", "vong", "In dãy số cách đều", "Mỗi lượt in k rồi tăng k thêm 3.", """
k = 2
while k < 12:
    print(k, end=" ")
    k = k + 3""", hoi="Vì sao 14 không được in?", dap="Khi k = 14 thì 14 < 12 là sai nên dừng lặp."),
        _canh("10-21-break", "vong", "break: thoát khỏi vòng lặp", "Gặp break là ra ngay, không lặp nữa.", """
for k in range(10):
    print(k, end=" ")
    if k == 2:
        break""", hoi="Số 3 có được in không?", dap="Không. Khi k = 2, in xong thì gặp break và thoát."),
    ]),
    22: ("Kiểu dữ liệu danh sách", [
        _canh("10-22-chi-so", "day", "Chỉ số bắt đầu từ 0", "Mỗi phần tử một khối, mỗi khối một chỉ số.", """
A = [1.5, 2, "Python", "List", 0]
print(A[0])
print(A[2])
print(len(A))""", day=["A"], loi={4: "`len(A)` đếm được 5 phần tử, chỉ số từ 0 đến 4."}, hoi="Phần tử cuối cùng có chỉ số mấy?", dap="len(A) - 1, ở đây là 4."),
        _canh("10-22-doi-xoa", "day", "Đổi và xóa phần tử", "Gán lại bằng chỉ số, xóa bằng lệnh del.", """
A = [1, 2, 3, 4, 5]
A[1] = "One"
del A[4]
print(len(A))""", day=["A"], loi={2: "Khối ở chỉ số 1 đổi thành `\"One\"`, các khối khác giữ nguyên.", 3: "`del A[4]` xóa khối ở chỉ số 4, danh sách ngắn đi một phần tử."}, hoi="Nếu xóa A[0] thì chỉ số của các phần tử còn lại thế nào?", dap="Các phần tử phía sau dồn lên, chỉ số giảm đi 1."),
        _canh("10-22-append", "day", "append() thêm vào cuối", "Danh sách dài ra, chỉ số nối tiếp.", """
A = [1, 2]
A.append(10)
A.append(7)
print(len(A))""", day=["A"], loi={2: "Số 10 vào cuối danh sách, nhận chỉ số 2.", 3: "Số 7 đứng sau 10, nhận chỉ số 3."}, hoi="Sau mỗi lần append(), độ dài tăng bao nhiêu?", dap="Tăng 1."),
        _canh("10-22-duyet", "day", "Duyệt danh sách theo chỉ số", "i chạy trên chỉ số, A[i] là giá trị.", """
A = [3, 2, 1, 5, 6]
for i in range(len(A)):
    print(A[i], end=" ")""", day=["A"], hoi="Phân biệt i và A[i] lúc robot đứng ở khối đầu tiên.", dap="i = 0 là chỉ số, A[0] = 3 là giá trị."),
        _canh("10-22-tong-duong", "day", "Tính tổng các số dương", "Gặp số lớn hơn 0 thì cộng vào S.", """
A = [4, -3, 6, -1]
S = 0
for i in range(len(A)):
    if A[i] > 0:
        S = S + A[i]
print(S)""", day=["A"], hoi="Muốn đếm số phần tử dương thì sửa dòng 5 thế nào?", dap="Đổi thành S = S + 1."),
    ]),
    23: ("Một số lệnh làm việc với dữ liệu danh sách", [
        _canh("10-23-in", "day", "Toán tử in: có hay không?", "Có thì True, không có thì False.", """
A = [1, 2, 3, 4, 5]
print(2 in A)
print(10 in A)""", day=["A"], loi={2: "Tìm thấy số 2 trong danh sách A nên kết quả là `True`.", 3: "Không khối nào mang số 10 nên kết quả là `False`."}, hoi="\"2\" in A cho kết quả gì?", dap="False, vì \"2\" là xâu còn trong A là số 2."),
        _canh("10-23-for-in", "day", "Duyệt nhanh bằng for … in", "Không cần chỉ số, k nhận luôn giá trị.", """
A = [10, 11, 12, 13]
for k in A:
    print(k, end=" ")""", day=["A"], hoi="k là chỉ số hay giá trị của phần tử?", dap="Là giá trị."),
        _canh("10-23-insert", "day", "insert() chèn vào giữa", "Các khối phía sau dời sang phải.", """
A = [1, 2, 6, 10]
A.insert(2, 5)
A.insert(0, 9)
print(len(A))""", day=["A"], loi={2: "Chèn số 5 vào chỉ số 2, các khối từ chỗ đó dời sang phải.", 3: "Chèn số 9 vào chỉ số 0, cả hàng dời sang phải."}, hoi="insert(0, x) và append(x) khác nhau thế nào?", dap="insert(0, x) chèn vào đầu, append(x) thêm vào cuối."),
        _canh("10-23-remove", "day", "remove() xóa theo giá trị", "Chỉ xóa phần tử đầu tiên tìm thấy.", """
A = [1, 5, 3, 5, 8]
A.remove(5)
A.remove(9)""", day=["A"], loi={2: "Xóa số 5 đầu tiên. Số 5 thứ hai vẫn còn.", 3: "[-ValueError-]. Trong danh sách không có số 9 nên Python báo lỗi."}, hoi="Làm sao để không bị lỗi khi phần tử không có trong danh sách?", dap="Kiểm tra trước: if 9 in A: rồi mới A.remove(9)."),
        _canh("10-23-clear", "day", "clear() xóa sạch danh sách", "Danh sách vẫn còn, chỉ là rỗng.", """
A = [1, 2, 3, 4, 5]
A.clear()
print(len(A))
A.append(7)""", day=["A"], loi={2: "`clear()` xóa mọi phần tử, A thành danh sách rỗng `[]`.", 4: "A vẫn dùng được: số 7 là phần tử đầu tiên, chỉ số 0."}, hoi="clear() khác del A[0] thế nào?", dap="clear() xóa tất cả, del A[0] chỉ xóa một phần tử."),
    ]),
    24: ("Xâu kí tự", [
        _canh("10-24-chi-so", "day", "Xâu là một dãy kí tự", "Mỗi kí tự có chỉ số, bắt đầu từ 0.", """
s = "Tin học"
print(len(s))
print(s[0])
print(s[4])""", day=["s"], loi={2: "`len(s)` là 7, dấu cách (khối ␣) cũng là một kí tự."}, hoi="s[3] là gì?", dap="Dấu cách."),
        _canh("10-24-khong-doi", "day", "Không đổi được từng kí tự của xâu", "Danh sách thì được, xâu thì không.", """
A = ["a", "b", "c"]
A[0] = "X"
s = "abc"
s[0] = "X\"""", day=["A", "s"], loi={2: "A là danh sách nên đổi được phần tử.", 4: "[-TypeError-]. s là xâu, Python không cho đổi từng kí tự."}, hoi="Muốn có xâu \"Xbc\" thì làm thế nào?", dap="Tạo xâu mới, ví dụ s = \"X\" + \"bc\"."),
        _canh("10-24-duyet", "day", "Duyệt từng kí tự của xâu", "ch lần lượt nhận từng kí tự.", """
s = "Python"
for ch in s:
    print(ch, end=" ")""", day=["s"], hoi="Viết cách duyệt theo chỉ số cho cùng kết quả.", dap="for i in range(len(s)): print(s[i], end=\" \")"),
        _canh("10-24-loc", "day", "Lọc các chữ số lẻ", "Ghép dần những kí tự cần lấy.", """
s = "81723"
skq = ""
for ch in s:
    if int(ch) % 2 != 0:
        skq = skq + ch
print(skq)""", day=["s"], hoi="Cuối cùng skq bằng gì? Kiểu dữ liệu gì?", dap="\"173\", kiểu xâu."),
    ]),
    25: ("Một số lệnh làm việc với xâu kí tự", [
        _canh("10-25-find", "day", "find() tìm vị trí xâu con", "Trả về chỉ số đầu tiên, không thấy thì -1.", """
s = "ab bc cd"
print("bc" in s)
print(s.find("b"))
print(s.find("cd"))
print(s.find("AB"))""", day=["s"], loi={2: "Xâu `\"bc\"` nằm trong s nên kết quả là `True`.", 3: "Kí tự b xuất hiện lần đầu ở chỉ số 1.", 4: "Xâu cd bắt đầu từ chỉ số 6.", 5: "Không có xâu AB (chữ hoa khác chữ thường) nên trả về `-1`."}, hoi="Vì sao find(\"AB\") cho -1 dù có \"ab\"?", dap="Python phân biệt chữ hoa và chữ thường."),
        _canh("10-25-split", "day", "split() tách xâu thành danh sách", "Mặc định tách ở dấu cách.", """
s = "Tiên học lễ"
A = s.split()
print(A[1])
print(len(A))""", day=["s", "A"], loi={2: "Cắt s ở mỗi dấu cách, được danh sách có 3 từ.", 4: "Danh sách A có 3 phần tử, còn xâu s có 11 kí tự."}, hoi="Xâu \"0,1,2\" thì tách bằng lệnh nào?", dap="split(\",\")"),
        _canh("10-25-join", "day", "join() nối danh sách thành xâu", "Ngược lại với split().", """
A = ["gà", "vịt", "chó"]
s = "-".join(A)
print(s)
print(len(s))""", day=["A", "s"], loi={2: "Nối các phần tử của A thành một xâu, giữa hai phần tử là dấu gạch nối."}, hoi="Xâu đứng trước .join() có vai trò gì?", dap="Là phần chen vào giữa các phần tử. Dùng \" \".join(A) thì chen dấu cách."),
        _canh("10-25-ten", "day", "Tách tên từ họ và tên", "Từ cuối cùng của danh sách là tên.", """
s = "Lê Thu Mai"
A = s.split()
n = len(A)
ten = A[n - 1]
print("Tên:", ten)""", day=["s", "A"], loi={2: "Cắt họ tên thành danh sách các từ.", 4: "Chỉ số cuối cùng là `n - 1`, ở đó là tên."}, hoi="Lấy họ thì dùng chỉ số mấy?", dap="Chỉ số 0: A[0]."),
    ]),
    26: ("Hàm trong Python", [
        _canh("10-26-tra-lai", "ham", "Hàm có trả lại giá trị", "Đưa vào một số, nhận về một số.", """
def inc(n):
    return n + 1
x = inc(3)
print(x)""", hoi="Khi Python đọc dòng def, thân hàm đã chạy chưa?", dap="Chưa. Phải gọi hàm thì thân hàm mới chạy."),
        _canh("10-26-khong-tra", "ham", "Hàm không trả lại giá trị", "Hàm chỉ làm việc, không gửi gì về.", """
def chao(msg):
    print("Xin chào", msg)
chao("An")
chao("Bình")""", hoi="Gọi hàm hai lần thì thân hàm chạy mấy lần?", dap="Hai lần, mỗi lần với một giá trị khác của msg."),
        _canh("10-26-hai-return", "ham", "Gặp return là hàm kết thúc", "Hàm có thể có nhiều lệnh return.", """
def chan(n):
    if n % 2 == 0:
        return True
    return False
print(chan(6))
print(chan(7))""", hoi="Với n = 6, dòng 4 có chạy không?", dap="Không, vì hàm đã kết thúc ở return True."),
    ]),
    27: ("Tham số của hàm", [
        _canh("10-27-tham-so", "ham", "Tham số và đối số", "Tham số là hộp chờ, đối số là giá trị đưa vào.", """
def f(a, b, c):
    return a + b + c
x, y = 5, 3
print(f(10, x, y))""", hoi="Đâu là tham số, đâu là đối số?", dap="a, b, c là tham số. 10, x, y là đối số."),
        _canh("10-27-dung-lai", "ham", "Viết một lần, dùng nhiều lần", "Cùng một hàm, mỗi lần đối số khác nhau.", """
def dt(a, b):
    return a * b
s1 = dt(4, 3)
s2 = dt(5, 2)
print(s1 + s2)""", hoi="Nếu không có hàm thì chương trình phải viết thế nào?", dap="Viết lại công thức ở từng chỗ cần tính, muốn sửa thì phải sửa nhiều chỗ."),
        _canh("10-27-thieu", "ham", "Đối số phải có giá trị", "Biến chưa được gán thì không truyền được.", """
def f(a, b):
    return a + b
print(f(1, 2))
print(f(a, b))""", loi={4: "[-NameError-]. Ở chương trình chính chưa có biến a, b. Hộp a, b của hàm đã biến mất."}, hoi="Sửa thế nào để dòng 4 chạy được?", dap="Gán a, b trước khi gọi, ví dụ a, b = 1, 2."),
    ]),
    28: ("Phạm vi của biến", [
        _canh("10-28-cuc-bo", "ham", "Biến trong hàm là biến riêng", "Hàm chạy xong, hộp trong phòng biến mất.", """
def func(a, b):
    n = 10
    a = a * 2
    return a + b + n
a, b = 1, 2
print(func(a, b))
print(a)""", hoi="Sau khi gọi hàm, a ở chương trình chính bằng mấy?", dap="Vẫn bằng 1. Hàm chỉ đổi hộp a trong phòng riêng của nó."),
        _canh("10-28-trung-ten", "ham", "Trùng tên, khác hộp", "t trong hàm không đụng tới t bên ngoài.", """
def f(n):
    t = n + 1
    return t
t = 10
print(f(5))
print(t)""", hoi="Dòng cuối in ra 6 hay 10?", dap="10, vì t bên ngoài không bị thay đổi."),
        _canh("10-28-doc-ngoai", "ham", "Hàm đọc được biến bên ngoài", "Trong phòng không có N thì nhìn ra ngoài.", """
def f(a, b):
    return a + b + N
N = 10
print(f(1, 2))""", hoi="Đổi N = 100 rồi gọi f(1, 2) thì được bao nhiêu?", dap="103."),
        _canh("10-28-global", "ham", "Từ khóa global", "Cho phép hàm đổi biến bên ngoài.", """
def f(n):
    global t
    t = 2 * n + 1
    return t
t = 10
print(f(1))
print(t)""", loi={7: "`t` ở chương trình chính giờ là 3, vì hàm đã đổi nó.", 3: "Nhờ `global t`, hàm đổi luôn hộp t ở chương trình chính thành {t}."}, hoi="Bỏ dòng global t thì dòng cuối in gì?", dap="In 10."),
    ]),
    29: ("Nhận biết lỗi chương trình", [
        _canh("10-29-cu-phap", "hop", "Lỗi cú pháp: SyntaxError", "Viết sai quy định nên không chạy được dòng nào.", """
print("Bắt đầu")
while True print("Hello")""", loi={2: "[-SyntaxError-]. Thiếu dấu hai chấm sau `while True`. Cả chương trình không chạy."}, hoi="Vì sao dòng 1 cũng không in ra?", dap="Python kiểm tra cú pháp cả chương trình trước khi chạy."),
        _canh("10-29-gia-tri", "hop", "Lỗi nhập dữ liệu: ValueError", "Người dùng gõ số thực, chương trình cần số nguyên.", """
n = int(input("Nhập n: "))
print(n + 1)""", nhap=["1.5"], loi={1: "[-ValueError-]. `int()` không đổi được xâu `\"1.5\"` thành số nguyên."}, hoi="Sửa chương trình thế nào để nhận được 1.5?", dap="Dùng float() thay cho int()."),
        _canh("10-29-chi-so", "day", "Lỗi chỉ số: IndexError", "Danh sách có 4 phần tử, vòng lặp chạy 5 lượt.", """
A = [1, 3, 10, 0]
for i in range(5):
    print(A[i], end=" ")""", day=["A"], loi={3: {"loi": "[-IndexError-]. Chỉ số 4 vượt quá giới hạn, A chỉ có chỉ số từ 0 đến 3."}}, hoi="Sửa dòng 2 thế nào cho đúng với mọi danh sách?", dap="for i in range(len(A)):"),
        _canh("10-29-ten-kieu", "hop", "NameError, TypeError, chia cho 0", "Mã lỗi cho biết loại lỗi.", """
m = 12
s = "3"
print(m + s)""", loi={3: "[-TypeError-]. Không cộng được số `12` với xâu `\"3\"`."}, hoi="Nếu gõ nhầm print(M) thì là lỗi gì? print(m / 0) thì sao?", dap="NameError vì chưa có biến M. ZeroDivisionError vì chia cho 0."),
        _canh("10-29-logic", "vong", "Lỗi lôgic: chạy được mà sai", "Đề bài: tính 1 + 2 + 3.", """
S = 0
for i in range(3):
    S = S + i
print(S)""", loi={4: "In ra {S} nhưng đúng phải là 6. Không có mã lỗi nào, phải tự phát hiện."}, hoi="Sai ở đâu, sửa thế nào?", dap="range(3) chỉ cho 0, 1, 2. Sửa thành range(1, 4)."),
    ]),
    30: ("Kiểm thử và gỡ lỗi chương trình", [
        _canh("10-30-ucln", "bang", "Điểm dừng và bảng theo dõi", "Tìm ƯCLN: dừng ở dòng 2, ghi lại m và n.", """
m, n = 20, 16
while m != n:
    if m < n:
        n = n - m
    else:
        m = m - n
print("ƯCLN là", m)""", cot=["m", "n"], dung_o=2, hoi="Nhìn bảng, vì sao vòng lặp dừng ở lần cuối?", dap="Vì m và n đã bằng nhau, điều kiện m != n là sai."),
        _canh("10-30-in-tg", "vong", "In giá trị trung gian", "Thêm print() để theo dõi biến sau mỗi lượt.", """
S = 0
for k in range(1, 4):
    S = S + k
    print("k =", k, "S =", S)""", hoi="Lệnh print ở dòng 4 giúp ích gì khi chương trình ra kết quả sai?", dap="Thấy được giá trị bắt đầu sai từ lượt nào."),
        _canh("10-30-sua-loi", "hop", "Tổng hai số sao lại là 57?", "Kiểm thử với 5 và 7, đúng phải là 12.", """
m = input("Nhập m: ")
n = input("Nhập n: ")
print("Tổng:", m + n)""", nhap=["5", "7"], loi={3: "`+` đang nối hai xâu nên ra 57. Cần đổi sang số bằng `int()`."}, hoi="Sửa lại dòng 1 và dòng 2.", dap="m = int(input(\"Nhập m: \")) và n = int(input(\"Nhập n: \"))."),
    ]),
    31: ("Thực hành viết chương trình đơn giản", [
        _canh("10-31-thua-so", "bang", "Phân tích ra thừa số nguyên tố", "Dừng ở dòng 8, xem m, k và NT.", """
m = 12
k = 2
NT = []
while m > 1:
    while m % k != 0:
        k = k + 1
    NT.append(k)
    m = m // k
print(NT)""", cot=["m", "k", "NT"], dung_o=8, loi={7: "k = {k} là ước của {m} nên thêm vào NT: {NT}."}, hoi="Vì sao k luôn là số nguyên tố?", dap="Mọi ước nhỏ hơn đã được chia hết khỏi m trước đó."),
        _canh("10-31-phuong-trinh", "re", "Xét trường hợp theo delta", "Delta âm thì vô nghiệm.", """
a, b, c = 1, 2, 5
delta = b*b - 4*a*c
if delta < 0:
    print("Vô nghiệm")
else:
    print("Có nghiệm")""", chi=["delta"], hoi="Với a = 1, b = -3, c = 2 thì robot đi đường nào?", dap="delta = 1 không nhỏ hơn 0, đi đường Sai và in Có nghiệm."),
    ]),
    32: ("Ôn tập lập trình Python", [
        _canh("10-32-nam-nhuan", "ham", "Kiểm tra năm nhuận", "Ghép hàm, rẽ nhánh và phép lấy dư.", """
def nhuan(y):
    if y % 100 == 0:
        return y % 400 == 0
    return y % 4 == 0
print(nhuan(2024))
print(nhuan(2100))""", hoi="Vì sao năm 2100 không nhuận?", dap="2100 chia hết cho 100 nhưng không chia hết cho 400."),
        _canh("10-32-ucln", "vong", "Tìm ƯCLN bằng số dư", "Thay (a, b) bằng (b, a % b) tới khi b = 0.", """
a, b = 24, 18
while b > 0:
    a, b = b, a % b
print("ƯCLN là", a)""", hoi="So với cách trừ dần, cách này nhanh hơn ở đâu?", dap="Một phép chia lấy dư thay cho nhiều lần trừ."),
        _canh("10-32-lon-nhat", "day", "Tìm số lớn nhất", "Gặp số lớn hơn thì cất vào lon.", """
A = [5, 2, 9, 7]
lon = A[0]
for k in A:
    if k > lon:
        lon = k
print(lon)""", day=["A"], hoi="Muốn tìm số nhỏ nhất thì sửa dòng nào?", dap="Dòng 4, đổi dấu > thành dấu <."),
    ]),
}

_rows = lambda table, *which: (table[0], [table[1][n] for n in which])

LOP_11 = {  # chỉ các bài lý thuyết cần hình động
    13: ("Cơ sở dữ liệu quan hệ", [
        _canh("11-13-ban-ghi", "ban_ghi", "Bản ghi và trường", "Hàng là bản ghi, cột là trường.", """
1. Mỗi hàng là một bản ghi
2. Mỗi cột là một trường
3. Mỗi ô là một giá trị""", bang={"Nhạc sĩ": NHAC_SI}, hoi="Bảng Bản nhạc có các trường Mid, Aid, TenBN và 6 hàng. Bảng có mấy trường, mấy bản ghi?", dap="3 trường, 6 bản ghi."),
        _canh("11-13-khoa-chinh", "khoa_chinh", "Khóa chính", "Mỗi giá trị khóa chỉ ứng với một hàng.", """
1. Aid có làm khóa được không?
2. Mid có làm khóa được không?
3. Tìm bản nhạc theo khóa
4. Thêm một hàng trùng khóa""", bang={"Bản nhạc": BAN_NHAC}, them=("0002", 3, "Bài ca mới"), hoi="Trong bảng này TenBN cũng không trùng. Vì sao vẫn nên chọn Mid làm khóa chính?", dap="Sau này có thể có hai bản nhạc trùng tên, còn mã Mid thì mỗi bản nhạc một mã, lại ngắn gọn."),
        _canh("11-13-khoa-ngoai", "khoa_ngoai", "Khóa ngoài", "Khóa ngoài chỉ đường sang bảng khác.", """
1. Hai bảng cùng có Aid
2. Tìm bản nhạc cần hỏi
3. Mang Aid sang bảng Nhạc sĩ
4. Lấy tên nhạc sĩ""", bang={"Bản nhạc": BAN_NHAC, "Nhạc sĩ": NHAC_SI}, hoi_ve="Xa khơi", hoi="Bảng Bản thu âm có hai trường Mid và Sid. Hai trường này là khóa ngoài chỉ sang bảng nào?", dap="Mid chỉ sang bảng Bản nhạc, Sid chỉ sang bảng Ca sĩ."),
        _canh("11-13-lien-ket", "lien_ket", "Liên kết theo khóa", "Hai hàng trùng khóa ghép thành một.", """
1. Tìm trường chung là Sid
2. Dò hàng trùng khóa
3. Ghép hai hàng thành một""", bang={"Bản thu âm": (("Mid", "Sid"), [("0001", "TK"), ("0001", "LD"), ("0005", "TK"), ("0005", "TN")]), "Ca sĩ": CA_SI}, khoa="Sid", lay=["Mid", "Sid", "TenCS"], dong=(1, 2, 3), hoi="Muốn biết thêm tên bản nhạc của mỗi bản thu âm thì liên kết tiếp với bảng nào, theo trường nào?", dap="Liên kết với bảng Bản nhạc theo trường Mid."),
        _canh("11-13-du-thua", "du_thua", "Vì sao tách nhiều bảng?", "Mỗi thông tin chỉ nên lưu một chỗ.", """
1. Một bảng chung: tên lặp lại
2. Sửa sót thì dữ liệu mâu thuẫn
3. Tách bảng: tên ghi một lần
4. Sửa một chỗ là đủ""", bang={"Một bảng chung": (("TenBN", "TenNS"), [("Trường ca sông Lô", "Văn Cao"), ("Tình ca", "Hoàng Việt"), ("Tiến về Hà Nội", "Văn Cao")]), "Bản nhạc": _rows(BAN_NHAC, 1, 2, 5), "Nhạc sĩ": _rows(NHAC_SI, 1, 2)},
              doi=("Văn Cao", "Nguyễn Văn Cao"), hoi="Nếu nhạc sĩ có 100 bản nhạc thì mỗi cách phải sửa bao nhiêu chỗ?", dap="Một bảng chung phải sửa 100 chỗ, tách bảng chỉ sửa 1 chỗ."),
    ]),
    14: ("SQL – Ngôn ngữ truy vấn có cấu trúc", [
        _canh("11-14-tao-bang", "sql_tao", "Tạo bảng và khóa chính", "Khai báo từng trường và kiểu dữ liệu.", """
CREATE TABLE bannhac (
  Mid CHAR(4),
  Aid INT,
  TenBN VARCHAR(128)
);
ALTER TABLE bannhac
  ADD PRIMARY KEY (Mid);""", kieu_cot={"Mid": "Trường `Mid` kiểu `CHAR(4)`: xâu có độ dài cố định 4 kí tự, ví dụ '0001'.", "Aid": "Trường `Aid` kiểu `INT`: số nguyên.", "TenBN": "Trường `TenBN` kiểu `VARCHAR(128)`: xâu dài ngắn tùy ý, tối đa 128 kí tự."},
              hoi="Vì sao TenBN dùng VARCHAR mà không dùng CHAR?", dap="Tên bản nhạc dài ngắn khác nhau. CHAR luôn chiếm đủ 128 kí tự nên lãng phí."),
        _canh("11-14-select", "sql_chon", "SELECT … FROM: chọn cột", "Lấy đúng những cột cần xem.", """
SELECT Mid, TenBN
FROM bannhac;""", bang={"bannhac": BAN_NHAC}, hoi="Muốn lấy tất cả các cột thì viết thế nào?", dap="SELECT * FROM bannhac;"),
        _canh("11-14-where", "sql_chon", "WHERE: lọc hàng", "Chỉ giữ hàng thỏa mãn điều kiện.", """
SELECT TenBN
FROM bannhac
WHERE Aid = 1;""", bang={"bannhac": BAN_NHAC}, hoi="Đổi điều kiện thành Aid = 5 thì kết quả có mấy hàng?", dap="Không có hàng nào, vì trong bảng không có bản nhạc có Aid bằng 5."),
        _canh("11-14-order", "sql_chon", "ORDER BY: sắp xếp", "Kết quả xếp tăng dần theo cột đã chọn.", """
SELECT hoten, diem
FROM bangdiem
ORDER BY diem;""", bang={"bangdiem": (("sbd", "hoten", "diem"), [(1, "An", 6.25), (2, "Bình", 8.5), (3, "Chi", 9.5), (4, "Dũng", 7.75), (5, "Hà", 7.25)])}, hoi="Muốn điểm cao đứng trước thì thêm từ khóa gì?", dap="Thêm DESC: ORDER BY diem DESC."),
        _canh("11-14-day-du", "sql_chon", "Một câu truy vấn đầy đủ", "Lọc hàng, chọn cột rồi sắp xếp.", """
SELECT Mid, TenBN
FROM bannhac
WHERE Aid = 2
ORDER BY TenBN;""", bang={"bannhac": BAN_NHAC}, hoi="Bỏ dòng ORDER BY thì kết quả khác gì?", dap="Vẫn đúng hai bản nhạc đó nhưng thứ tự không được bảo đảm theo tên."),
        _canh("11-14-join", "sql_noi", "INNER JOIN: liên kết hai bảng", "Ghép hàng có cùng giá trị Aid.", """
SELECT bannhac.TenBN,
       nhacsi.TenNS
FROM bannhac
INNER JOIN nhacsi
ON bannhac.Aid
   = nhacsi.Aid;""", bang={"bannhac": _rows(BAN_NHAC, 0, 1, 4, 5), "nhacsi": _rows(NHAC_SI, 0, 1, 2)}, khoa="Aid", lay=["TenBN", "TenNS"], dong=(4, 5, 1), chay=True, hoi="Vì sao Hoàng Việt không có trong kết quả?", dap="Trong bảng bannhac của ví dụ không có hàng nào có Aid = 3."),
        _canh("11-14-insert", "sql_sua", "INSERT INTO: thêm hàng", "Hàng mới được thêm vào bảng.", """
INSERT INTO nhacsi VALUES
  (5, 'Phú Quang'),
  (6, 'Phan Huỳnh Điểu');""", bang={"nhacsi": NHAC_SI}, hoi="Aid là khóa chính. Thêm (4, 'Phú Quang') thì có được không?", dap="Không, vì Aid = 4 đã có trong bảng."),
        _canh("11-14-update", "sql_sua", "UPDATE: sửa dữ liệu", "Tìm đúng hàng rồi thay giá trị mới.", """
UPDATE nhacsi
SET TenNS = 'Hoàng Hiệp'
WHERE Aid = 6;""", bang={"nhacsi": (NHAC_SI[0], [*NHAC_SI[1], (5, "Phú Quang"), (6, "Phan Huỳnh Điểu")])}, hoi="Nếu bỏ dòng WHERE thì bảng nhacsi sẽ thế nào?", dap="Cả 6 hàng đều có TenNS là Hoàng Hiệp."),
        _canh("11-14-delete", "sql_sua", "DELETE: xóa hàng", "Chỉ xóa hàng thỏa mãn điều kiện.", """
DELETE FROM bannhac
WHERE Mid = '0005';""", bang={"bannhac": BAN_NHAC}, hoi="Đổi điều kiện thành Aid = 2 thì mấy hàng bị xóa?", dap="Hai hàng: 0002 và 0006."),
        _canh("11-14-avg", "sql_chon", "AVG: tính trung bình cộng", "Nhiều hàng gộp lại thành một giá trị.", """
SELECT AVG(tb)
FROM diemtoan_11A;""", bang={"diemtoan_11A": (("hoten", "tb"), [("An", 8), ("Bình", 6.5), ("Chi", 9), ("Dũng", 7.5)])}, hoi="Kết quả của câu này có mấy hàng, mấy cột?", dap="Một hàng, một cột."),
    ]),
}
KHO = {10: LOP_10, 11: LOP_11}
# Bài chưa có cảnh nhưng tên gần giống bài có cảnh: nhận ra để không chèn nhầm
CHUA_CO = {11: ["Lưu trữ dữ liệu và khai thác thông tin phục vụ quản lí", "Cơ sở dữ liệu", "Hệ quản trị cơ sở dữ liệu và hệ cơ sở dữ liệu", "Bảo mật và an toàn hệ cơ sở dữ liệu"]}


def lessons(lop: int) -> list[dict]:
    return [{"bai": bai, "ten": ten, "canh": canh} for bai, (ten, canh) in KHO.get(lop, {}).items()]


def find(ma: str) -> dict | None:
    return next((c for bai in KHO.values() for _, canh in bai.values() for c in canh if c["ma"] == ma), None)
