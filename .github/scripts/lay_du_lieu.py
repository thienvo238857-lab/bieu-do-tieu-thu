#!/usr/bin/env python3
"""Lấy số liệu app OEE từ Supabase, ghi ra CSV + JSON (chạy bởi .github/workflows/lay-du-lieu.yml).

Biến môi trường:
  DB_URL     chuỗi kết nối của tài khoản chỉ đọc (bí mật, không ghi vào file nào)
  KHO_RIENG  'true' nếu kho đang chạy là Private
  PSQL       đường dẫn psql (mặc định 'psql')
Tham số: thư mục ghi file. Chỉ in TÊN BẢNG và SỐ DÒNG, không in số liệu.
"""
import csv
import datetime
import json
import os
import subprocess
import sys

CHUNG_NGAY = [('Ca', 'Ca làm việc'), ('Kíp', 'Kíp'), ('Nhà máy', 'Nhà máy'), ('Bộ phận', 'Bộ phận')]
NGUON = ('Nguồn', '"Phiếu nhập" hoặc "Giao ca" (xem lưu ý về 2 nguồn ở đầu file)')
MA_PBC = ('Mã phiếu / báo cáo', 'Mã nội bộ của phiếu hoặc báo cáo giao ca')
KEM = ' (trống nếu không kèm tên / ghi chú)'
TT = ('Trạng thái', 'Trạng thái phiếu / báo cáo')
MAY_DC = ('Máy / dây chuyền', 'Máy hoặc dây chuyền')
SP = [('Mã SP', 'Mã sản phẩm'), ('Tên SP', 'Tên sản phẩm')]
TT6 = [('TT1 Hỏng hóc (phút)', 'Tổn thất 1: hỏng hóc thiết bị'), ('TT2 Chuẩn bị điều chỉnh (phút)', 'Tổn thất 2: chuẩn bị, điều chỉnh'),
       ('TT3 Dừng ngắn (phút)', 'Tổn thất 3: dừng ngắn, chạy không tải'), ('TT4 Giảm tốc độ (phút)', 'Tổn thất 4: giảm tốc độ'),
       ('TT5 Lỗi quá trình (phút)', 'Tổn thất 5: lỗi trong quá trình'), ('TT6 Lỗi khởi động (phút)', 'Tổn thất 6: lỗi khởi động')]

# (tên file, nội dung, [(cột, giải thích)]) — thứ tự cột ở đây là thứ tự cột trong file CSV
BANG = [
    ('san_luong_san_xuat', 'Sản lượng Sản xuất', [NGUON, ('Ngày', 'Ngày sản xuất'), *CHUNG_NGAY, MAY_DC, *SP, ('Đơn vị', 'Đơn vị tính'),
        ('SL kế hoạch', 'Sản lượng kế hoạch'), ('Tổng SL', 'Tổng sản lượng làm ra'), ('SL lỗi', 'Số lượng lỗi'), ('SL đạt', 'Số lượng đạt'),
        ('Còn lại', 'Kế hoạch trừ đạt'), TT, MA_PBC]),
    ('san_luong_dong_goi', 'Sản lượng Đóng gói theo sản phẩm / lô / xe', [NGUON, ('Ngày đóng gói', 'Ngày đóng gói'), *CHUNG_NGAY, MAY_DC,
        ('Ngày SX', 'Ngày sản xuất của bán thành phẩm'), *SP, ('Mã lô', 'Mã lô'), ('STT xe SX', 'Số thứ tự xe'), ('Kíp SX', 'Kíp đã sản xuất'),
        ('Mã TP', 'Mã thành phẩm'), ('Tên thành phẩm', 'Tên thành phẩm'), ('Thùng', 'Số thùng'), ('Lẻ', 'Số lẻ'), ('Tổng SKU', 'Tổng SKU'),
        ('Tổng SL (chai / hũ)', 'Tổng số chai / hũ'), TT, MA_PBC]),
    ('loi_nguyen_lieu_san_xuat', 'Lỗi nguyên liệu / bao bì trước sản xuất (1 dòng = 1 lỗi)', [('Ngày', 'Ngày'), *CHUNG_NGAY,
        ('Loại NL / bao bì', 'Loại nguyên liệu hoặc bao bì'), ('Nhà cung cấp', 'Nhà cung cấp'), ('Lô NL', 'Lô nguyên liệu'),
        ('Ngày nhập NL', 'Ngày nhập'), ('Ngày SX của NL', 'Ngày sản xuất của nguyên liệu'), ('Mã SP đang chạy', 'Mã sản phẩm đang chạy'),
        ('Tên SP đang chạy', 'Tên sản phẩm đang chạy'), ('Lỗi', 'Tên lỗi'), ('SL lỗi', 'Số lượng lỗi'), ('Ghi chú', 'Ghi chú gõ tay' + KEM),
        ('Trạng thái báo cáo', 'Trạng thái'), ('Người giao', 'Người giao ca' + KEM), ('Mã báo cáo', 'Mã nội bộ')]),
    ('loi_qc_dau_vao_dong_goi', 'Lỗi QC đầu vào Đóng gói (1 dòng = 1 lỗi của 1 lô / xe)', [NGUON, ('Ngày đóng gói', 'Ngày đóng gói'),
        *CHUNG_NGAY, MAY_DC, ('Ngày SX', 'Ngày sản xuất'), *SP, ('Loại bao bì', 'Lon / Chai'), ('Mã lô / mẻ pha chế', 'Mã lô hoặc mẻ'),
        ('STT xe SX', 'Số thứ tự xe'), ('Kíp SX', 'Kíp đã sản xuất'), ('Số lớp trên xe', 'Số lớp'),
        ('SL tổng kiểm', 'Chỉ ghi ở dòng lỗi đầu của lô, nên cộng cột này không bị trùng'), ('Lỗi', 'Tên lỗi'), ('SL lỗi', 'Số lượng lỗi'),
        ('Tỷ lệ lỗi %', 'SL lỗi / SL tổng kiểm'), ('Ghi chú', 'Ghi chú gõ tay' + KEM), TT, MA_PBC]),
    ('loi_trong_qua_trinh', 'Lỗi sản phẩm trong quá trình sản xuất / đóng gói (1 dòng = 1 lỗi)', [NGUON, ('Khu', 'Sản xuất / Đóng gói'),
        ('Ngày', 'Ngày'), *CHUNG_NGAY, MAY_DC, *SP, ('Loại lỗi', 'Trong quá trình / Khởi động'), ('Lỗi', 'Tên lỗi'), ('SL lỗi', 'Số lượng lỗi'),
        ('Ghi chú', 'Ghi chú gõ tay' + KEM), TT, MA_PBC]),
    ('dung_may', 'Từng lần dừng máy', [('Nguồn', '"Phiếu nhập", "Giao ca Kỹ thuật" hoặc "Giao ca"'), ('Ngày', 'Ngày'), *CHUNG_NGAY,
        ('Máy', 'Máy'), ('Dây chuyền', 'Dây chuyền'), ('Máy phụ trợ', 'true = lò hơi, khí nén…'), ('Mã lỗi', 'Mã lỗi'), ('Tên lỗi', 'Tên lỗi'),
        ('Nhóm tổn thất', '1 đến 6'), ('Tên nhóm tổn thất', 'Tên nhóm tổn thất'), ('Loại lỗi', 'Loại lỗi'), ('Mức độ', 'Mức độ'),
        ('Giờ bắt đầu', 'Giờ bắt đầu dừng'), ('Giờ kết thúc', 'Giờ chạy lại'), ('Số phút', 'Số phút dừng'), ('Dừng ngắn', 'true = dừng ngắn'),
        ('Lỗi gốc', 'Khi đếm lỗi / vẽ Pareto chỉ lấy true'), ('Máy gây lỗi', 'Máy gây lỗi'), ('Tình trạng', 'Tình trạng xử lý'),
        ('Người xử lý', 'Người xử lý' + KEM), ('Ghi chú', 'Ghi chú gõ tay' + KEM), ('Ghi chú xử lý', 'Ghi chú xử lý' + KEM), TT, MA_PBC]),
    ('con_nguoi', 'Con người theo báo cáo giao ca (1 dòng "Tổng hợp ca" + từng dòng Vắng / Tăng ca / Kỷ luật)', [('Ngày', 'Ngày'),
        ('Loại ngày', 'Ngày thường / Chủ nhật / Làm bù / Ngày lễ. Chủ nhật và Ngày lễ không tính định biên, vắng'), *CHUNG_NGAY,
        ('Loại dòng', 'Tổng hợp ca / Vắng / Tăng ca / Kỷ luật'), ('Người', 'Tên người' + KEM), ('Hình thức / kết quả', 'Hình thức nghỉ, kết quả kỷ luật'),
        ('Số giờ', 'Số giờ vắng hoặc tăng ca'), ('Lý do / lỗi vi phạm', 'Lý do (không kèm tên thì chỉ có lý do tăng ca)'),
        ('Ghi chú', 'Ghi chú gõ tay' + KEM), ('Định biên', 'Chỉ ở dòng Tổng hợp ca'), ('Có mặt', 'Chỉ ở dòng Tổng hợp ca'),
        ('Vắng cả ngày', 'Chỉ ở dòng Tổng hợp ca'), ('Giờ vắng', 'Chỉ ở dòng Tổng hợp ca'), ('Giờ tăng ca', 'Chỉ ở dòng Tổng hợp ca'),
        ('Trạng thái báo cáo', 'Trạng thái'), ('Người giao', 'Người giao ca' + KEM), ('Mã báo cáo', 'Mã nội bộ')]),
    ('oee_theo_ngay', 'Chỉ số OEE, A, P, Q đã tính sẵn theo ngày, ở 4 cấp: Máy, Bộ phận, Nhà máy, Toàn hệ thống', [('Ngày', 'Ngày'),
        ('Cấp', 'Lọc đúng 1 cấp trước khi vẽ'), ('Nhà máy', 'Nhà máy'), ('Bộ phận', 'Bộ phận'), ('Mã máy', 'Mã máy (cấp Máy)'),
        ('Tên máy', 'Tên máy (cấp Máy)'), ('Cách tính', 'Liên tục / Theo mẻ / Phụ trợ'), ('Chỉ máy phụ trợ', 'true = chỉ có máy phụ trợ'),
        ('Số phiếu', 'Số phiếu'), ('TG chạy kế hoạch (phút)', 'Thời gian chạy kế hoạch'), ('TG dừng (phút)', 'Thời gian dừng'),
        ('TG chạy (phút)', 'Thời gian chạy'), ('Tổng SL', 'Tổng sản lượng'), ('SL đạt', 'Số đạt'), ('SL lỗi khởi động', 'Lỗi khởi động'),
        ('SL lỗi quá trình', 'Lỗi quá trình'), ('Availability %', 'A'), ('Performance %', 'P'), ('Quality %', 'Q'), ('OEE %', 'OEE'),
        ('OEE mục tiêu %', 'Mục tiêu (cấp Máy)'), ('Đánh giá', 'Xanh / Vàng / Đỏ (cấp Máy)'), ('OPE %', 'OPE'), ('Loading %', 'Loading'),
        ('TEEP %', 'TEEP'), ('Số lần dừng', 'Số lần dừng'), ('Số lần hỏng', 'Số lần hỏng'), ('Phút hỏng', 'Phút hỏng'),
        ('MTBF (giờ)', 'MTBF'), ('MTTR (phút)', 'MTTR'), *TT6, ('Tổng 6 tổn thất (phút)', 'Tổng 6 tổn thất'),
        ('Phụ trợ: độ sẵn sàng %', 'Máy phụ trợ'), ('Phụ trợ: MTBF (giờ)', 'Máy phụ trợ'), ('Phụ trợ: MTTR (phút)', 'Máy phụ trợ'),
        ('Số dây chuyền + máy đơn', 'Số đơn vị')]),
    ('oee_chi_tiet', 'Chỉ số từng máy × từng phiếu, có ca, kíp, sản phẩm; dùng để tự gộp theo tuần / tháng', [('Ngày', 'Ngày'), *CHUNG_NGAY,
        ('Mã máy', 'Mã máy'), ('Tên máy', 'Tên máy'), ('Dây chuyền', 'Dây chuyền'), *SP, ('Đơn vị', 'Đơn vị tính'),
        ('Máy phụ trợ', 'true = máy phụ trợ: bỏ ra khi tính OEE'), ('Tính sản lượng', 'Chỉ cộng sản lượng ở dòng true (tránh cộng trùng trong dây chuyền)'),
        ('Tính được OEE', 'true = có tốc độ định mức và có thời gian chạy kế hoạch'), ('TG chạy kế hoạch (phút)', 'Thời gian chạy kế hoạch'),
        ('TG dừng (phút)', 'Thời gian dừng'), ('TG chạy (phút)', 'Thời gian chạy'), ('TG lý tưởng (phút)', 'Tổng SL ÷ tốc độ định mức'),
        ('TG hiệu quả (phút)', 'SL đạt ÷ tốc độ định mức'), ('Tổng SL', 'Tổng sản lượng'), ('SL lỗi khởi động', 'Lỗi khởi động'),
        ('SL lỗi quá trình', 'Lỗi quá trình'), ('SL đạt', 'Số đạt'), ('Availability %', 'A của dòng'), ('Performance %', 'P của dòng'),
        ('Quality %', 'Q của dòng'), ('OEE %', 'OEE của dòng'), ('Số lần dừng', 'Số lần dừng'), ('Số lần hỏng', 'Số lần hỏng'),
        ('Phút hỏng', 'Phút hỏng'), *TT6, TT, ('Mã phiếu', 'Mã nội bộ'), ('Mã phiếu dây chuyền', 'Các máy cùng 1 phiếu dây chuyền có chung mã')]),
]

LUU_Y = """# Số liệu app OEE — giải thích file

Mỗi bảng có 2 file cùng nội dung: `.csv` (mở bằng Excel) và `.json` (cho trang web).
Cả thư mục này được **ghi đè mỗi đêm**: đừng sửa tay hay để file khác vào đây. `cap_nhat.json` ghi giờ cập nhật và số dòng.

## Lưu ý để vẽ đúng

1. **Hai nguồn, đừng cộng chung.** Cột `Nguồn` có "Phiếu nhập" và "Giao ca": cùng một việc được ghi ở hai nơi.
   Khi cộng chỉ lấy một nguồn. Trang Tổng quan của app tính sản lượng theo "Phiếu nhập".
2. **Đừng lấy trung bình các cột %.** Muốn gộp theo tuần / tháng, dùng `oee_chi_tiet`, bỏ dòng `Máy phụ trợ` = true rồi tính:
   - A = Σ `TG chạy` ÷ Σ `TG chạy kế hoạch`
   - Chỉ với dòng `Tính được OEE` = true: P = Σ `TG lý tưởng` ÷ Σ `TG chạy`; Q = Σ `TG hiệu quả` ÷ Σ `TG lý tưởng`;
     OEE = Σ `TG hiệu quả` ÷ Σ `TG chạy kế hoạch`
3. `oee_theo_ngay` có 4 cấp trong cùng file: lọc đúng một `Cấp` trước khi cộng hay vẽ.
4. Số đã sửa trong app (kể cả ngày cũ) được cập nhật ở lần xuất kế tiếp.
"""


def lay(ten):
    lenh = f"select xuat_bieu_do.lay('{ten}')"   # ten lấy từ BANG, không phải dữ liệu ngoài
    kq = subprocess.run([os.environ.get('PSQL', 'psql'), '-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-c', lenh, '-d', os.environ['DB_URL']],
                        capture_output=True, encoding='utf-8', env={**os.environ, 'PGCLIENTENCODING': 'UTF8'})
    if kq.returncode != 0:
        sys.exit(f'Không lấy được bảng {ten}:\n{kq.stderr.strip()}')
    return json.loads(kq.stdout)


def o_csv(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    if isinstance(v, str) and v[:1] in ('=', '+', '@', '\t'):
        return "'" + v   # chữ gõ tay không được chạy như công thức khi mở bằng Excel
    return v


def main():
    ra = sys.argv[1]
    # database quyết định có kèm tên người / ghi chú hay không; có kèm thì kho bắt buộc phải Private
    kem_ten = bool(lay('thong_tin')[0]['kem_ten'])
    if kem_ten and os.environ.get('KHO_RIENG') != 'true':
        sys.exit('Số liệu đang kèm tên người nhưng kho này không phải Private: dừng, không ghi file. Chuyển kho sang Private hoặc báo người gửi số liệu tắt kèm tên.')
    du_lieu = {}
    for ten, _, cot in BANG:   # lấy đủ mọi bảng rồi mới ghi file: lỗi giữa chừng thì giữ nguyên số của đêm trước
        dong = lay(ten)
        if dong:
            thieu = [c for c, _ in cot if c not in dong[0]]
            if thieu:
                sys.exit(f'Bảng {ten} thiếu cột {thieu} — báo người gửi số liệu chạy lại file SQL của họ')
        du_lieu[ten] = dong
    os.makedirs(ra, exist_ok=True)
    mo_ta = [LUU_Y]
    for ten, noi_dung, cot in BANG:
        dong = du_lieu[ten]
        ten_cot = [c for c, _ in cot]
        ten_cot += [c for c in (dong[0] if dong else {}) if c not in ten_cot]
        with open(os.path.join(ra, ten + '.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(ten_cot)
            w.writerows([o_csv(d.get(c)) for c in ten_cot] for d in dong)
        with open(os.path.join(ra, ten + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            than = ',\n'.join(json.dumps(d, ensure_ascii=False, separators=(',', ':')) for d in dong)
            f.write('[\n' + than + '\n]\n' if dong else '[]\n')
        mo_ta.append(f'\n## {ten} — {noi_dung}\n\n| Cột | Giải thích |\n|---|---|\n' + ''.join(f'| {c} | {g} |\n' for c, g in cot))
        print(f'{ten}: {len(dong)} dòng')
    with open(os.path.join(ra, 'HUONG_DAN.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join(mo_ta))
    gio_vn = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=7)
    with open(os.path.join(ra, 'cap_nhat.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'cap_nhat_luc_gio_viet_nam': gio_vn.strftime('%Y-%m-%d %H:%M'), 'kem_ten_nguoi_va_ghi_chu': kem_ten,
                   'so_dong': {t: len(d) for t, d in du_lieu.items()}}, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('Kèm tên người và ghi chú gõ tay:', 'CÓ' if kem_ten else 'KHÔNG')


if __name__ == '__main__':
    main()
