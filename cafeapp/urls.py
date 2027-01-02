from django.urls import path

from . import views
from . import expense_views
from cafeapp import snooker_views

urlpatterns = [
    path(
    "admin-login/",
    views.admin_login,
    name="admin_login"
),

path(
    "admin-logout/",
    views.admin_logout,
    name="admin_logout"
),
    path(
        "",
        views.home,
        name="home"
    ),

    path(
        "menu/<int:table_id>/",
        views.menu,
        name="menu"
    ),
    # urls.py
    path('admin-panel/orders/<int:order_id>/bill/', views.admin_order_bill, name='admin_order_bill'),

    path(
        "menu/<int:table_id>/add/<int:item_id>/",
        views.add_to_cart,
        name="add_to_cart"
    ),
    path("table/<str:table_number>/category/<int:category_id>/",views.category_items, name="category_items"),

    path(
        "cart/<int:table_id>/",
        views.cart,
        name="cart"
    ),

    path(
        "cart/<int:table_id>/increase/<int:item_id>/",
        views.increase_quantity,
        name="increase_quantity"
    ),

    path(
        "cart/<int:table_id>/decrease/<int:item_id>/",
        views.decrease_quantity,
        name="decrease_quantity"
    ),

    path(
        "cart/<int:table_id>/remove/<int:item_id>/",
        views.remove_from_cart,
        name="remove_from_cart"
    ),
    path(
    "cart/<int:table_id>/place-order/",
    views.place_order,
    name="place_order"
    ),

path(
    "order/<int:table_id>/<int:order_id>/success/",
    views.order_success,
    name="order_success"
),

path("admin-accept-order/", views.admin_accept_order, name="admin_accept_order"),
path(
    "admin-dashboard/",
    views.admin_dashboard,
    name="admin_dashboard"
),
path(
    "admin-orders/",
    views.admin_orders,
    name="admin_orders"
),
path(
    "admin-orders/<int:order_id>/",
    views.admin_order_detail,
    name="admin_order_detail"
),
path(
    "admin-menu/",
    views.admin_menu,
    name="admin_menu"
),
path(
    "admin-menu/add/",
    views.admin_add_menu,
    name="admin_add_menu"
),
path(
    "admin-categories/",
    views.admin_categories,
    name="admin_categories"
),

path(
    "admin-categories/add/",
    views.admin_add_category,
    name="admin_add_category"
),
path(
    "admin-menu/<int:item_id>/edit/",
    views.admin_edit_menu,
    name="admin_edit_menu"
),

path(
    "admin-menu/<int:item_id>/delete/",
    views.admin_delete_menu,
    name="admin_delete_menu"
),
path(
    "admin-categories/<int:category_id>/edit/",
    views.admin_edit_category,
    name="admin_edit_category"
),

path(
    "admin-categories/<int:category_id>/delete/",
    views.admin_delete_category,
    name="admin_delete_category"
),
path(
    "admin-tables/",
    views.admin_tables,
    name="admin_tables"
),

path(
    "admin-tables/add/",
    views.admin_add_table,
    name="admin_add_table"
),
path("admin-snooker/", snooker_views.admin_snooker, name="admin_snooker"),

path(
    "admin-tables/<int:table_id>/edit/",
    views.admin_edit_table,
    name="admin_edit_table"
),

path(
    "admin-qr/",
    views.admin_qr_codes,
    name="admin_qr_codes"
),

path(
    "admin-qr/<int:table_id>/",
    views.admin_generate_qr,
    name="admin_generate_qr"
),
path(
    "admin-new-orders/",
    views.admin_new_orders,
    name="admin_new_orders"
),
path(
    "admin-banners/",
    views.admin_banners,
    name="admin_banners"
),

path(
    "admin-banners/<int:banner_id>/toggle/",
    views.admin_banner_toggle,
    name="admin_banner_toggle"
),

path(
    "admin-banners/<int:banner_id>/delete/",
    views.admin_banner_delete,
    name="admin_banner_delete"
),
path(
    "table/<int:table_id>/customize/<int:item_id>/",
    views.save_customization,
    name="save_customization",
),

path(
    "order/<int:table_id>/my-orders/",
    views.my_orders,
    name="my_orders"
),
path("admin-expenses/", expense_views.admin_expenses, name="admin_expenses"),
path("admin-expenses/<int:expense_id>/edit/", expense_views.admin_expenses, name="admin_edit_expense"),
path("admin-expenses/<int:expense_id>/delete/", expense_views.admin_delete_expense, name="admin_delete_expense"),
path("admin-analytics/", views.admin_analytics, name="admin_analytics"),
path("admin-table-map/", views.admin_table_map, name="admin_table_map"),
path("admin-table-map/status/", views.admin_table_status, name="admin_table_status"),
path("admin-table-map/action/", views.admin_table_action, name="admin_table_action"),
path("admin-menu/<int:item_id>/customizations/", views.admin_item_customizations, name="admin_item_customizations"),
path("admin-menu/<int:item_id>/customizations/add-group/", views.admin_add_group, name="admin_add_group"),
path("admin-menu/group/<int:group_id>/toggle/", views.admin_toggle_group, name="admin_toggle_group"),
path("admin-menu/group/<int:group_id>/delete/", views.admin_delete_group, name="admin_delete_group"),
path("admin-menu/group/<int:group_id>/add-option/", views.admin_add_option, name="admin_add_option"),
path("admin-menu/option/<int:option_id>/update/", views.admin_update_option, name="admin_update_option"),
path("admin-menu/option/<int:option_id>/toggle/", views.admin_toggle_option, name="admin_toggle_option"),
path("admin-menu/option/<int:option_id>/delete/", views.admin_delete_option, name="admin_delete_option"),
path("admin-manual-order/", views.admin_manual_order, name="admin_manual_order"),
path("orders/<int:order_id>/delete/", views.admin_order_delete, name="admin_order_delete"),
]
# project urls.py
from django.conf import settings
from django.conf.urls.static import static

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
