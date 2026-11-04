# Complete use-case catalogue for the three business roles.
# Fields: name, precondition, main flow, alternative, result, evidence, requirement.
UCS = [
('Đăng nhập bằng Google', 'Có danh tính Google; cấu hình OIDC hoạt động.', 'Chọn đăng nhập; xác minh danh tính Google; hệ thống kiểm tra liên kết thành viên và chuyển đến bước MFA.', 'Danh tính chưa được cấp quyền chuyển sang UC05; callback không hợp lệ bị từ chối.', 'Có phiên tạm để hoàn tất MFA, chưa được đọc dữ liệu SOC.', '/api/auth/google/start; /callback', 'FR01'),
('Thiết lập xác thực hai yếu tố', 'Đã đăng nhập Google; tài khoản chưa kích hoạt TOTP.', 'Nhận mã QR; thêm vào ứng dụng xác thực; nhập mã xác nhận và lưu các mã khôi phục được cấp.', 'Mã sai hoặc thiết lập hết hạn phải thử lại; không ghi đè TOTP đã kích hoạt.', 'TOTP được bật; phiên đã hoàn tất MFA được tạo.', '/api/auth/mfa/setup; /confirm', 'FR01'),
('Xác thực bằng TOTP hoặc mã khôi phục', 'Có phiên tạm và TOTP đã được kích hoạt.', 'Nhập mã TOTP; hệ thống kiểm tra mã và thay phiên tạm bằng phiên đã hoàn tất MFA.', 'Mất thiết bị: dùng mã khôi phục một lần; mã sai, đã dùng hoặc quá giới hạn thử bị từ chối.', 'Người dùng được truy cập theo vai trò hiện tại.', '/api/auth/mfa/verify; /recovery', 'FR01'),
('Đăng xuất', 'Có phiên đăng nhập hoặc phiên đăng ký.', 'Chọn đăng xuất; hệ thống thu hồi phiên hiện tại và xóa cookie đăng nhập.', 'Phiên hết hạn được xử lý như chưa đăng nhập; không suy ra đăng xuất tất cả thiết bị.', 'Phiên hiện tại không còn sử dụng được.', '/api/auth/logout', 'FR01'),
('Gửi yêu cầu gia nhập tổ chức', 'Danh tính Google đã được xác minh nhưng chưa có tư cách thành viên.', 'Nhập mã tổ chức và ghi chú; gửi yêu cầu; theo dõi trạng thái xét duyệt.', 'Mã tổ chức sai bị từ chối; yêu cầu pending hoặc approved không được gửi trùng; yêu cầu bị từ chối có thể gửi lại.', 'Yêu cầu pending được lưu; chưa có quyền truy cập dữ liệu.', '/api/auth/join-request; /api/auth/status', 'FR02'),
('Mời thành viên vào tổ chức', 'Admin đã hoàn tất MFA.', 'Nhập email và một trong ba vai trò; tạo liên kết mời; người được mời dùng danh tính Google phù hợp để tiếp nhận.', 'Lời mời hết hạn, đã dùng hoặc không khớp danh tính bị từ chối; liên kết được trả cho Admin, không mặc định gửi email.', 'Lời mời gắn với tenant và vai trò được lưu.', '/api/auth/invitations', 'FR03'),
('Xét duyệt yêu cầu gia nhập', 'Admin đã hoàn tất MFA; có yêu cầu pending trong tenant.', 'Xem danh sách; chọn yêu cầu; duyệt kèm vai trò hoặc từ chối; hệ thống lưu người xét duyệt và thời điểm.', 'Yêu cầu đã xử lý hoặc danh tính đã liên kết gây xung đột; yêu cầu khác tenant không được truy cập.', 'Yêu cầu approved hoặc rejected; chỉ khi duyệt mới cấp tư cách thành viên.', '/api/admin/join-requests; /{id}/review', 'FR02'),
('Xem danh sách thành viên', 'Admin đã hoàn tất MFA.', 'Mở trang người dùng; hệ thống trả danh sách thành viên, vai trò và trạng thái liên kết danh tính trong tenant.', 'Thành viên SOC và trưởng SOC bị từ chối tại API quản trị.', 'Admin có thông tin để quản lý thành viên.', '/api/admin/users', 'FR03'),
('Thay đổi vai trò thành viên', 'Admin đã hoàn tất MFA; người cần đổi quyền thuộc cùng tenant.', 'Chọn thành viên; chọn admin, analyst hoặc senior_analyst; hệ thống kiểm tra và lưu vai trò cùng nhật ký.', 'Không cho tự đổi vai trò; người dùng khác tenant hoặc quyền Admin đã thay đổi bị từ chối.', 'Vai trò mới có hiệu lực khi hệ thống kiểm tra quyền ở yêu cầu tiếp theo.', '/api/admin/users/{id}/role', 'FR03'),
('Đặt câu hỏi điều tra bằng ngôn ngữ tự nhiên', 'Có phiên MFA và dữ liệu trong tenant.', 'Chọn nguồn và mô hình nếu cần; nhập câu hỏi; hệ thống lập QueryIR, biên dịch, kiểm duyệt rồi hiển thị SQL chờ quyết định.', 'Câu hỏi thiếu thông tin chuyển UC11; lỗi lập kế hoạch được thông báo; có thể chuyển UC19 khi không dùng được AI.', 'Lượt điều tra được lưu ở trạng thái chờ duyệt, cần làm rõ hoặc thất bại.', '/api/chat; /api/meta/*', 'FR04–FR05'),
('Làm rõ và hỏi tiếp trong phiên điều tra', 'Đã có phiên hội thoại; có câu hỏi cần làm rõ hoặc kết quả trước đó.', 'Nhập thông tin bổ sung hoặc câu hỏi tiếp; hệ thống dùng ngữ cảnh phiên để tạo lượt mới.', 'Nguồn không thuộc tenant bị từ chối; ngữ cảnh đã xóa không còn được mang theo.', 'Lượt mới có liên kết phiên; câu trả lời làm rõ có parent_run_id phù hợp.', '/api/chat', 'FR04'),
('Xem xét SQL và kết quả kiểm duyệt', 'Có lượt chờ duyệt trong tenant.', 'Mở lượt điều tra; đọc SQL, giải thích và kết quả Guardrail; quyết định duyệt, sửa hoặc từ chối.', 'Lượt không tồn tại hoặc khác tenant không được xem; thao tác quyết định phải kiểm tra lại trạng thái.', 'Người sử dụng có cơ sở quyết định; chưa chạy truy vấn kết quả chính.', '/api/runs/{id}; approval-panel', 'FR06'),
('Chỉnh sửa SQL trước khi duyệt', 'Lượt ở trạng thái awaiting_approval.', 'Sửa SQL trong bảng duyệt; gửi SQL đã sửa cùng quyết định UC14; hệ thống chạy lại kiểm duyệt trước khi thực thi.', 'SQL sửa vi phạm bị chặn; thao tác sửa chưa gửi chỉ nằm trên giao diện, không có API lưu bản nháp riêng.', 'Chỉ SQL sửa đạt kiểm tra mới được thực thi.', '/api/runs/{id}/approve: edited_sql', 'FR06'),
('Phê duyệt thực thi truy vấn', 'Lượt thuộc tenant và đang awaiting_approval.', 'Xác nhận duyệt; hệ thống ghi người duyệt, chuyển xử lý nền, thực thi truy vấn rồi tạo kết quả và đánh giá.', 'Trạng thái không phù hợp trả xung đột; SQL sửa không đạt hoặc truy vấn lỗi làm lượt thất bại.', 'Lượt kết thúc với kết quả hoặc lỗi; quyết định được ghi kiểm toán.', '/api/runs/{id}/approve', 'FR06–FR07'),
('Từ chối thực thi truy vấn', 'Lượt thuộc tenant và đang awaiting_approval.', 'Chọn từ chối, có thể nhập lý do; hệ thống lưu quyết định và cập nhật trạng thái rejected.', 'Lượt đã chuyển trạng thái không được từ chối lại.', 'Truy vấn kết quả chính không được chạy.', '/api/runs/{id}/reject', 'FR06'),
('Xem kết quả và dấu vết điều tra', 'Lượt điều tra tồn tại trong tenant.', 'Theo dõi trạng thái; xem bảng, biểu đồ, nhận định MITRE, bằng chứng, bước xử lý và lời gọi công cụ được trả về.', 'Không có dữ liệu thì hiển thị kết quả rỗng; lỗi Security Agent có thể vẫn giữ bảng và biểu đồ.', 'Người dùng đánh giá kết quả và có thể chọn UC21 hoặc hỏi tiếp UC11.', '/api/runs/{id}; turn-bubble', 'FR07'),
]
UCS += [
('Xem lịch sử và mở lại phiên điều tra', 'Có phiên MFA; đã có phiên điều tra được lưu.', 'Mở lịch sử phiên của mình; chọn một phiên; hệ thống tải các lượt và tóm tắt ngữ cảnh để xem hoặc hỏi tiếp.', 'Phiên không tồn tại hoặc khác tenant không được đọc; API lấy phiên kiểm tra tenant, chưa giới hạn riêng chủ sở hữu.', 'Lịch sử được khôi phục trên giao diện.', '/api/sessions; /api/sessions/{id}', 'FR09'),
('Xóa ngữ cảnh và bắt đầu phiên mới', 'Có phiên MFA; có phiên cần đặt lại ngữ cảnh.', 'Chọn bắt đầu lại; hệ thống xóa ngữ cảnh mang theo; giao diện mở hội thoại mới.', 'Nếu xóa ngữ cảnh lỗi, giao diện vẫn có thể tạo phiên mới; lịch sử phiên cũ không bị xóa.', 'Các câu hỏi mới không dùng ngữ cảnh đã xóa.', 'DELETE /api/sessions/{id}/context', 'FR09'),
('Tra cứu sự kiện bằng bộ lọc', 'Có phiên MFA; có dữ liệu thuộc tenant.', 'Nhập bộ lọc và thời gian; hệ thống chạy truy vấn sự kiện giới hạn rồi trả danh sách bản ghi.', 'Bộ lọc không hợp lệ bị từ chối; không có dữ liệu trả danh sách rỗng. Đây cũng là đường tra cứu khi AI không sẵn sàng.', 'Người dùng nhận bản ghi chi tiết qua đường truy cập dành cho chuyên viên.', '/api/events/search', 'FR08'),
('Xem chi tiết sự kiện', 'Có phiên MFA và mã sự kiện cần xem.', 'Mở sự kiện; hệ thống lấy các trường chuẩn hóa và nội dung gốc được phép trong tenant.', 'Sự kiện không tồn tại hoặc nằm ngoài phạm vi truy cập không được trả về.', 'Có bằng chứng chi tiết để kiểm tra nhận định; log thô không được tự đưa vào ngữ cảnh LLM.', '/api/events/{id}', 'FR08'),
('Đào sâu từ kết quả tổng hợp', 'Có lượt chạy với kết quả tổng hợp trong tenant.', 'Chọn dòng kết quả hoặc điểm biểu đồ; hệ thống dựng điều kiện tương ứng và trả các sự kiện liên quan có giới hạn.', 'Lượt hoặc dữ liệu chọn không hợp lệ bị từ chối; không tìm thấy sự kiện trả kết quả rỗng.', 'Người dùng chuyển từ thống kê sang bằng chứng để tiếp tục UC20.', '/api/runs/{id}/drilldown', 'FR08'),
('Theo dõi dashboard an ninh', 'Có phiên MFA.', 'Mở dashboard; chọn khoảng thời gian; xem số liệu tổng quan, diễn biến, phân bố, nhóm đứng đầu và sự kiện gần đây.', 'Chưa có dữ liệu hiển thị trạng thái rỗng; lỗi tải từng nhóm phải được thông báo.', 'Thành viên và trưởng SOC có thông tin tình hình theo tenant.', '/api/dashboard/*', 'FR10'),
('Tra cứu nhật ký kiểm toán', 'Có phiên MFA.', 'Mở nhật ký; chọn loại hoạt động và giới hạn số bản ghi; xem hành động, người thực hiện và thông tin truy vấn được lưu.', 'Không có bản ghi khớp trả danh sách rỗng; không suy ra quyền sửa hoặc xóa nhật ký.', 'Trưởng SOC có căn cứ rà soát hoạt động; API hiện cũng cho hai vai trò còn lại đọc.', '/api/audit', 'FR10'),
('Phân tích tệp log đầu vào', 'Có phiên MFA và tệp log được hỗ trợ.', 'Chọn tệp và nguồn; hệ thống nhận diện định dạng, trường và mẫu dữ liệu để chuẩn bị ánh xạ.', 'Tệp không đọc được hoặc định dạng không hỗ trợ được báo lỗi.', 'Có cấu trúc mẫu cho UC26–UC28; chưa commit dữ liệu sự kiện.', '/api/ingest/analyze', 'FR11'),
('Xem trước dữ liệu từ cơ sở dữ liệu nguồn', 'Có phiên MFA và thông tin kết nối nguồn được hỗ trợ.', 'Nhập kết nối và lựa chọn dữ liệu; hệ thống đọc mẫu, trả các trường để xây dựng mapping.', 'Kết nối lỗi, truy vấn nguồn không hợp lệ hoặc không có dữ liệu được thông báo.', 'Có mẫu để kiểm tra trước khi nhập bằng UC29.', '/api/ingest/db-preview', 'FR11'),
('Xây dựng và chỉnh sửa mapping', 'Có phiên MFA; biết các trường nguồn và trường chuẩn.', 'Chọn trường đích, kiểu chuyển đổi và quy tắc; hệ thống sinh YAML hoặc người dùng sửa YAML để chuẩn hóa.', 'Quy tắc sai cấu trúc hoặc chuyển đổi không hỗ trợ bị từ chối khi kiểm tra; không thực thi mã tùy ý.', 'Có mapping để chạy thử; chưa ghi dữ liệu sự kiện.', '/api/mapping/columns; /build-yaml', 'FR11'),
('Yêu cầu AI đề xuất mapping', 'Có phiên MFA; có danh sách trường và dịch vụ mô hình khả dụng.', 'Chọn đề xuất mapping và tùy chọn gửi mẫu; hệ thống kết hợp luật với gợi ý AI; người dùng rà soát kết quả.', 'AI lỗi vẫn giữ phần ánh xạ bằng luật; include_samples có thể gửi giá trị mẫu cho mô hình.', 'Có đề xuất để chỉnh sửa ở UC26; không tự commit.', '/api/mapping/propose', 'FR11'),
('Chạy thử mapping và kiểm tra chất lượng', 'Có mapping và mẫu dữ liệu; phiên MFA hợp lệ.', 'Chạy thử; hệ thống parse, chuẩn hóa và báo lỗi, tỷ lệ thành công cùng kết quả chất lượng.', 'Mapping hoặc dữ liệu không đạt được trả về để chỉnh sửa, không bỏ qua bước kiểm tra.', 'Có kết quả đánh giá trước khi nạp; dry-run không đăng ký một lần commit.', '/api/ingest/dry-run', 'FR11'),
('Nạp dữ liệu vào hệ thống', 'Có phiên MFA; có tệp hoặc kết nối nguồn và mapping hợp lệ.', 'Xác nhận nạp; pipeline kiểm tra lại, chuẩn hóa, ghi ClickHouse và lưu nguồn, quy tắc, công việc cùng chất lượng.', 'Lỗi trước bước ghi dừng nạp; lỗi tác vụ được thông báo. Nạp lại thay phân vùng tenant–nguồn–tháng bị ảnh hưởng.', 'Dữ liệu sự kiện được cập nhật; có lịch sử để theo dõi bằng UC32.', '/api/ingest/commit; /db-import', 'FR11'),
('Quản lý mẫu mapping', 'Có phiên MFA.', 'Xem danh sách hoặc chi tiết mẫu; lưu mapping thành mẫu hoặc cập nhật khi dùng cùng khóa mẫu trong tenant; xóa mẫu tự tạo khi không còn cần.', 'Được đọc mẫu dựng sẵn và mẫu của tenant; không được xóa mẫu dựng sẵn hoặc truy cập mẫu của tenant khác.', 'Mẫu được tạo, cập nhật qua thao tác lưu, chọn để áp dụng hoặc xóa theo yêu cầu.', '/api/mapping/templates; /{id}', 'FR12'),
('Xem danh sách và chi tiết nguồn dữ liệu', 'Có phiên MFA.', 'Mở danh sách nguồn; chọn nguồn để xem thông tin đăng ký và sử dụng khi điều tra hoặc nạp dữ liệu.', 'Nguồn khác tenant không được trả về; danh sách có thể rỗng.', 'Người dùng xác định phạm vi dữ liệu đang có; không suy ra có CRUD nguồn đầy đủ.', '/api/sources; /api/sources/{id}', 'FR12'),
('Theo dõi công việc nạp và chất lượng dữ liệu', 'Có phiên MFA.', 'Xem lịch sử nạp; chọn công việc; xem trạng thái, số lượng xử lý và các kết quả kiểm tra chất lượng.', 'Công việc không tồn tại hoặc khác tenant không được đọc; chưa có kết quả chất lượng thì hiển thị phù hợp.', 'Có căn cứ xác định lần nạp thành công hoặc cần xử lý lại.', '/api/ingest/jobs; /{id}/quality', 'FR12'),
]
assert len(UCS) == 32

# Compact UML views preserve three distinct human actors.
def role_uc_diagram(name, ids, title):
    im,d=diagram(name,1800,1170)
    d.rectangle((470,35,1755,1120),outline='#334155',width=3)
    label(d,(1110,78),title,34,True)
    actors=[('Admin',170,220),('Thành viên SOC',170,560),('Trưởng SOC',170,900)]
    for nm,x,y in actors: actor(d,x,y,nm)
    ys=[170+j*(840/max(1,len(ids)-1)) for j in range(len(ids))]
    for role_index,(_,x,y) in enumerate(actors):
        bus=330+role_index*43
        active=[cy for no,cy in zip(ids,ys) if not(6<=no<=9) or role_index==0]
        if not active: continue
        d.line([(x+53,y+8),(bus,y+8)],fill='#64748b',width=2)
        d.line([(bus,min(active+[y+8])),(bus,max(active+[y+8]))],fill='#64748b',width=2)
        for cy in active: d.line([(bus,cy+(role_index-1)*8),(560,cy+(role_index-1)*8)],fill='#64748b',width=2)
    short={3:'Xác thực TOTP hoặc mã khôi phục',10:'Đặt câu hỏi điều tra',11:'Làm rõ và hỏi tiếp',12:'Xem SQL và kết quả kiểm duyệt',13:'Chỉnh sửa SQL trước khi duyệt',16:'Xem kết quả và dấu vết',17:'Xem và mở lại phiên',18:'Xóa ngữ cảnh và bắt đầu lại',25:'Xem trước dữ liệu CSDL',26:'Xây dựng và sửa mapping',27:'Đề xuất mapping bằng AI',28:'Chạy thử và kiểm tra chất lượng',31:'Xem danh sách và chi tiết nguồn',32:'Theo dõi nạp và chất lượng'}
    for no,cy in zip(ids,ys):
        box(d,(560,cy-45,1695,cy+45),f'UC{no:02d}  '+short.get(no,UCS[no-1][0]),42,True)
    save(im,name)

role_uc_diagram('uc_identity',list(range(1,10)),'XÁC THỰC VÀ QUẢN LÝ THÀNH VIÊN')
role_uc_diagram('uc_investigation',list(range(10,19)),'ĐIỀU TRA VÀ PHÊ DUYỆT TRUY VẤN')
role_uc_diagram('uc_monitoring',list(range(19,24)),'TRA CỨU SỰ KIỆN VÀ GIÁM SÁT')
role_uc_diagram('uc_ingestion',list(range(24,33)),'NẠP DỮ LIỆU VÀ QUẢN LÝ MAPPING')
def build_uc_section():
    h('2.2. Phân tích hệ thống')
    p('Hệ thống có ba tác nhân người sử dụng: Admin, thành viên SOC và trưởng SOC. Mỗi tác nhân được thể hiện riêng trong mô hình nghiệp vụ, dù một số API hiện áp dụng cùng điều kiện truy cập. Danh mục dưới đây tách 32 use case theo mục tiêu sử dụng, bao quát xác thực, quản trị thành viên, điều tra, giám sát và quản lý dữ liệu.')
    h('2.2.1. Tác nhân và trách nhiệm nghiệp vụ',3)
    table('Ba tác nhân người sử dụng', ['Tác nhân','Mã vai trò','Trách nhiệm nghiệp vụ'], [
        ('Admin','admin','Quản lý tư cách thành viên, lời mời và vai trò trong tenant; có thể sử dụng các chức năng nghiệp vụ được cấp quyền.'),
        ('Thành viên SOC','analyst','Thực hiện điều tra, tra cứu sự kiện, xem bằng chứng và theo dõi các lượt xử lý.'),
        ('Trưởng SOC','senior_analyst','Rà soát truy vấn và kết quả điều tra; phê duyệt hoặc từ chối truy vấn; theo dõi dashboard và nhật ký để giám sát hoạt động SOC.')
    ],[3.2,3.4,9.4])
    p('Trong báo cáo, senior_analyst được gọi là trưởng SOC theo mô hình nghiệp vụ của đề tài. Giao diện hiện có chỗ ghi “Chuyên viên cấp cao”; đây là khác biệt tên hiển thị cần thống nhất khi hoàn thiện sản phẩm. Trưởng SOC là tác nhân độc lập, không bị gộp vào thành viên SOC.')
    p('Người đang xin gia nhập là trạng thái trước khi được gán một trong ba vai trò, không phải vai trò nghiệp vụ thứ tư. UC05 được sử dụng ở trạng thái này. Google OIDC cung cấp danh tính; dịch vụ LLM hỗ trợ lập kế hoạch và phân tích; CSDL nguồn cung cấp dữ liệu nhập. Data Agent và Security Agent là thành phần xử lý bên trong hệ thống.')
    page()
    h('2.2.2. Phân quyền và điều kiện sử dụng',3)
    p('Ma trận quyền phản ánh điều kiện được kiểm tra trong mã nguồn. Admin có quyền quản lý thành viên; các chức năng điều tra, giám sát và nạp dữ liệu hiện yêu cầu phiên đã hoàn tất MFA và kiểm tra phạm vi tenant, chưa có nhánh phân quyền riêng cho senior_analyst. Vì vậy, khác biệt trách nhiệm của trưởng SOC phải được giữ trong mô hình tác nhân, đồng thời không được mô tả thành hạn chế truy cập đã triển khai.')
    table('Phạm vi quyền và các giới hạn hiện tại',['Phạm vi','Quy tắc'],[
        ('Quản lý thành viên','UC06–UC09 chỉ cho Admin. Kiểm tra vai trò diễn ra tại API; không chỉ ẩn nút trên giao diện.'),
        ('Nghiệp vụ dùng chung','UC10–UC32 hiện cho cả ba vai trò sau MFA. Không có cơ chế bắt buộc người duyệt phải là trưởng SOC hoặc khác người tạo truy vấn.'),
        ('Lịch sử điều tra','Danh sách phiên lọc theo người dùng; lấy một phiên hoặc lượt chạy theo mã kiểm tra tenant. Chưa có màn hình hàng đợi riêng giao việc cho trưởng SOC.'),
        ('Phạm vi tổ chức','Tenant lấy từ phiên máy chủ. Mã tổ chức trong yêu cầu gia nhập chỉ xác định nơi xin tham gia, không cấp quyền đọc dữ liệu.'),
        ('Xác thực và gia nhập','UC01–UC04 dùng cho cả ba vai trò tùy trạng thái phiên; UC05 dùng trước khi được cấp vai trò.'),
        ('Quản trị ngoài phạm vi','Chưa có chức năng UI/API đầy đủ để phân công ca, giao vụ việc, khóa hoặc xóa tài khoản, quản lý tenant hay cấu hình toàn hệ thống.')
    ],[4.2,11.8])
    p('Nếu yêu cầu nghiệp vụ cần giới hạn duyệt SQL, nạp log hoặc đọc kiểm toán cho một vai trò cụ thể, cần bổ sung chính sách và kiểm tra tương ứng ở Backend. Tài liệu này ghi nhận khoảng cách đó; không coi các hạn chế chưa hiện thực là tính năng sẵn có.')
    # Inventory includes roles separately on every row.
    groups=[(1,9,'Xác thực và quản trị thành viên'),(10,23,'Điều tra và giám sát'),(24,32,'Quản lý dữ liệu')]
    for k,(first,last,title) in enumerate(groups):
        page()
        if k==0: h('2.2.3. Danh mục use case và ma trận quyền',3)
        p('C = được sử dụng theo điều kiện của UC; — = không có quyền; T = trạng thái trước khi được cấp vai trò. Các cột TV và Trưởng lần lượt là thành viên SOC và trưởng SOC.')
        rows=[]
        for no in range(first,last+1):
            u=UCS[no-1]
            rights=('T','T','T') if no==5 else ('C','—','—') if 6<=no<=9 else ('C','C','C')
            rows.append((f'UC{no:02d}',u[0],*rights,u[6]))
        mt=table('Danh mục UC '+title.lower(),['Mã','Mục tiêu','Admin','TV','Trưởng','Yêu cầu'],rows,[1.5,6.4,1.9,1.1,2.1,3.0])
        for row in mt.rows:
            for ci in (0,2,3,4):
                for q in row.cells[ci].paragraphs:q.alignment=WD_ALIGN_PARAGRAPH.CENTER
        if k==0:p('UC01 đi đến UC02 khi chưa thiết lập TOTP, hoặc UC03 khi đã thiết lập. UC05 chỉ gửi yêu cầu; UC07 mới quyết định cấp tư cách thành viên. UC06 tạo liên kết mời, không phải chức năng gửi email tự động.')
        if k==1:p('UC12 là bước xem xét trước quyết định; UC13 là nhánh sửa tùy chọn của UC14; UC15 là quyết định thay thế UC14. UC16 bao gồm bảng, biểu đồ, nhận định MITRE và dấu vết xử lý. Chọn nguồn, mô hình và khoảng thời gian là tùy chọn trong UC10, không phải quản trị cấu hình hệ thống.')
        if k==2:p('UC29 có hai biến thể: nhập tệp và nhập từ CSDL. UC30 gồm đọc mẫu dựng sẵn, đọc mẫu của tenant, lưu mới, cập nhật qua thao tác lưu cùng khóa và xóa mẫu tự tạo. Tiện ích CSV hiện chưa được nối vào luồng giao diện nên chưa được tính là một UC xuất báo cáo đã hoàn thiện.')
    diagrams=[('uc_identity','Xác thực và quản lý thành viên','UC05 mô tả trạng thái người xin gia nhập trước khi được cấp vai trò. Đường nối đến các UC dùng chung thể hiện khả năng sử dụng; UC06–UC09 chỉ nối với Admin.'),
              ('uc_investigation','Điều tra và phê duyệt truy vấn','Cả ba tác nhân đều được thể hiện riêng. Trưởng SOC tham gia rà soát và quyết định truy vấn; hiện API không áp dụng yêu cầu duyệt độc lập giữa hai người.'),
              ('uc_monitoring','Tra cứu sự kiện và giám sát hoạt động','Trưởng SOC sử dụng dashboard và kiểm toán để rà soát hoạt động SOC. Thành viên SOC và Admin cũng có quyền đọc theo hiện thực hiện tại.'),
              ('uc_ingestion','Nạp dữ liệu và quản lý mapping','Các UC nạp dữ liệu hiện dùng điều kiện current_user(), chưa giới hạn riêng Admin. Phạm vi dữ liệu được ràng buộc theo tenant.')]
    for k,(name,title,note) in enumerate(diagrams):
        page()
        if k==0:h('2.2.4. Biểu đồ use case theo nhóm chức năng',3)
        h('2.2.4.'+str(k+1)+'. '+title,3)
        fig(name,title+' với ba tác nhân người sử dụng')
        p(note)
        p('Các đường nối là quan hệ tham gia giữa tác nhân và use case. Không sử dụng kế thừa vai trò để suy ra quyền ngoài ma trận. Quan hệ trước sau giữa các UC được mô tả trong kịch bản; xác thực là tiền điều kiện của các chức năng nghiệp vụ.')
    for start in range(0,32,3):
        page()
        if start==0:
            h('2.2.5. Đặc tả các use case',3)
            p('Quy ước: “ba vai trò” là Admin, thành viên SOC và trưởng SOC. Tiền điều kiện MFA luôn kèm kiểm tra tenant; các thao tác ghi từ trình duyệt phải đáp ứng kiểm tra CSRF.')
        for i in range(start,min(start+3,32)):
            name,pre,flow,alt,post,api,fr=UCS[i]
            no=i+1
            who='Admin' if 6<=no<=9 else 'người xin gia nhập trước khi được cấp vai trò' if no==5 else 'ba vai trò'
            h(f'UC{no:02d} {name}',3)
            # Compact but complete user-goal specification: actor, precondition, main, alternatives, outcome.
            for txt in [f'Tác nhân: {who}. Tiền điều kiện: {pre}', 'Luồng chính: '+flow, 'Thay thế và ngoại lệ: '+alt, 'Hậu điều kiện: '+post]:
                q=p(txt); q.paragraph_format.space_before=Pt(3)
                q.paragraph_format.first_line_indent=Cm(0)
        # Individual endpoint trace stays in a readable compact paragraph.
        q=p('Đối chiếu hiện thực: '+'; '.join(f'UC{i+1:02d}: {UCS[i][5]}' for i in range(start,min(start+3,32)))+'.')
        q.paragraph_format.first_line_indent=Cm(0)
        for run in q.runs: run.font.size=Pt(11)
    page()
