from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path

from parking import api, crud, views as v

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth.LoginView.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("doi-mat-khau/", auth.PasswordChangeView.as_view(template_name="form.html", success_url="/ho-so/",
         extra_context={"title": "Đổi mật khẩu"}), name="doi_mat_khau"),
    path("", v.home, name="home"),
    path("xe-vao/", v.xe_vao, name="xe_vao"),
    path("xe-ra/", v.tim_xe_ra, name="tim_xe_ra"),
    path("xe-ra/<int:pk>/", v.xe_ra, name="xe_ra"),
    path("doc-bien/", v.doc_bien, name="doc_bien"),
    path("xe-ra/<int:pk>/ve/", v.ve_gui, name="ve_gui"),
    path("chot-ca/", v.chot_ca, name="chot_ca"),
    path("api/bai/", api.bai, name="api_bai"),
    path("api/doanh-thu/", api.doanh_thu, name="api_doanh_thu"),
    path("ve-thang/", v.ve_thang, name="ve_thang"),
    path("ve-thang/<int:pk>/", v.ve_thang_doi, name="ve_thang_doi"),
    path("hoa-don/", v.hoa_don, name="hoa_don"),
    path("hoa-don/<str:number>/", v.hoa_don_ct, name="hoa_don_ct"),
    path("ql/o-do/tao-nhieu/", crud.tao_nhieu_o, name="tao_nhieu_o"),
    path("xe/<int:pk>/", v.ho_so_xe, name="ho_so_xe"),
    path("khach/<int:pk>/", v.ho_so_khach, name="ho_so_khach"),
    path("ql/<slug:key>/", crud.danh_sach, name="danh_sach"),
    path("ql/<slug:key>/them/", crud.sua, name="them"),
    path("ql/<slug:key>/<int:pk>/", crud.sua, name="sua"),
    path("nhan-vien/", crud.nhan_vien, name="nhan_vien"),
    path("nhan-vien/<int:pk>/", crud.sua_nhan_vien, name="sua_nhan_vien"),
    path("khach/<int:pk>/tai-khoan/", crud.tk_khach, name="tk_khach"),
    path("khach/<int:pk>/khoa/", crud.khoa_khach, name="khoa_khach"),
    path("nhat-ky/", crud.nhat_ky, name="nhat_ky"),
    path("cua-toi/", v.cua_toi, name="cua_toi"),
    path("bang-gia/", v.bang_gia, name="bang_gia"),
    path("ho-so/", v.ho_so, name="ho_so"),
    path("media/<path:path>", v.anh, name="anh"),
]
urlpatterns += [path(f"{name.replace('_', '-')}/", include(f"{name}.urls")) for name in settings.EXTRA_APPS]
