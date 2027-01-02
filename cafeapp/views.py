from io import BytesIO
import qrcode
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import user_passes_test, login_required
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache

from .models import Table, Category, MenuItem, Order, OrderItem, Banner
from .pricing import build_cart_lines, get_customization_config
from decimal import Decimal, InvalidOperation
from .pricing import build_cart_lines, get_customization_config,active_groups
from .models import (
    Table, Category, MenuItem, Order, OrderItem, Banner,
    CustomizationGroup, CustomizationOption,
)

# =========================
# AUTHENTICATION
# =========================
@never_cache
def admin_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("admin_dashboard")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None and user.is_staff:
            login(request, user)
            return redirect("admin_dashboard")

        return render(
            request,
            "cafeapp/admin_login.html",
            {"error": "Invalid username or password."}
        )

    return render(request, "cafeapp/admin_login.html")


def admin_logout(request):
    logout(request)
    return redirect("admin_login")


def home(request):
    return render(request, "cafeapp/home.html")


def is_admin_user(user):
    return user.is_authenticated and user.is_staff


# =========================
# MENU
# =========================

def menu(request, table_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    categories = Category.objects.prefetch_related(
        Prefetch(
            "menu_items",
            queryset=MenuItem.objects.filter(is_available=True)
        )
    ).order_by("order", "name")

    banners = Banner.objects.filter(is_active=True)

    cart_data = request.session.get("cart", {})
    cart_count = sum(int(qty) for qty in cart_data.values())

    # Total includes customization extras, same as the cart page.
    _, cart_total = build_cart_lines(
        cart_data,
        request.session.get("cart_options", {}),
    )

    return render(
        request,
        "cafeapp/menu.html",
        {
            "table": table,
            "categories": categories,
            "banners": banners,
            "cart_count": cart_count,
            "cart_total": cart_total,
        }
    )


# =========================
# ADD TO CART
# =========================

@require_POST
def add_to_cart(request, table_id, item_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    item = get_object_or_404(
        MenuItem,
        id=item_id,
        is_available=True
    )

    cart_data = request.session.get("cart", {})
    key = str(item.id)

    cart_data[key] = int(cart_data.get(key, 0)) + 1

    request.session["cart"] = cart_data
    request.session["cart_table"] = table.table_number

    return redirect("cart", table_id=table.table_number)


# =========================
# VIEW CART
# =========================
def cart(request, table_id):
    table = get_object_or_404(Table, table_number=table_id, is_active=True)

    cart_items, total = build_cart_lines(
        request.session.get("cart", {}),
        request.session.get("cart_options", {}),
    )

    total_qty = sum(line["quantity"] for line in cart_items)

    return render(
        request,
        "cafeapp/cart.html",
        {
            "table": table,
            "cart_items": cart_items,
            "total": total,
            "total_qty": total_qty,
        },
    )
# =========================
# QUANTITY CONTROLS
# =========================

@require_POST
def increase_quantity(request, table_id, item_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    item = get_object_or_404(
        MenuItem,
        id=item_id,
        is_available=True
    )

    cart_data = request.session.get("cart", {})
    key = str(item.id)

    cart_data[key] = int(cart_data.get(key, 0)) + 1
    request.session["cart"] = cart_data

    return redirect("cart", table_id=table.table_number)


@require_POST
def decrease_quantity(request, table_id, item_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    item = get_object_or_404(
        MenuItem,
        id=item_id,
        is_available=True
    )

    cart_data = request.session.get("cart", {})
    key = str(item.id)

    if key in cart_data:
        quantity = int(cart_data[key]) - 1

        if quantity <= 0:
            del cart_data[key]
        else:
            cart_data[key] = quantity

        request.session["cart"] = cart_data

    return redirect("cart", table_id=table.table_number)


@require_POST
def remove_from_cart(request, table_id, item_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    cart_data = request.session.get("cart", {})
    key = str(item_id)

    cart_data.pop(key, None)
    request.session["cart"] = cart_data

    saved_options = request.session.get("cart_options", {})
    saved_options.pop(key, None)
    request.session["cart_options"] = saved_options

    request.session.modified = True

    return redirect("cart", table_id=table.table_number)


# =========================
# SAVE ITEM CUSTOMIZATION
# =========================

SPICE_LEVELS = ["Mild", "Medium", "Hot"]
SUGAR_LEVELS = ["No sugar", "Less", "Normal", "Extra"]

@require_POST
def save_customization(request, table_id, item_id):
    table = get_object_or_404(Table, table_number=table_id, is_active=True)
    item = get_object_or_404(MenuItem, id=item_id, is_available=True)

    cart_data = request.session.get("cart", {})
    key = str(item.id)

    if key not in cart_data:
        return redirect("cart", table_id=table.table_number)

    post = request.POST
    notes = post.get("notes", "").strip()[:250]
    groups = active_groups(item)

    if groups:
        # Admin-defined options: save the chosen option ids.
        chosen = []

        for group, options in groups:
            valid = {str(o.id): o for o in options}
            picked = [v for v in post.getlist(f"group_{group.id}") if v in valid]

            if group.choice_type == "single":
                picked = picked[:1]

            # A required group always gets a choice (the default, or the first).
            if not picked and group.is_required:
                fallback = next((o for o in options if o.is_default), options[0])
                picked = [str(fallback.id)]

            chosen.extend(int(v) for v in picked)

        selected = {"options": chosen, "notes": notes}

    else:
        # Old hard-coded options (items with no admin groups yet).
        config = get_customization_config(item)

        def checked(name):
            return post.get(name) in ("on", "yes")

        spice = post.get("spice", "Mild")
        if spice not in SPICE_LEVELS:
            spice = "Mild"

        selected = {"notes": notes}

        if config["type"] == "pizza":
            size = post.get("size", "Regular")
            if size not in config["sizes"]:
                size = "Regular"

            selected["size"] = size
            selected["extra_cheese"] = checked("extra_cheese")
            selected["toppings"] = [
                t.strip()[:50] for t in post.getlist("toppings") if t.strip()
            ]
            selected["spicy"] = spice

        elif config["type"] == "burger":
            selected["extra_cheese"] = checked("extra_cheese")
            selected["spicy"] = spice

        elif config["type"] == "drink":
            size = post.get("size", "Regular")
            if size not in ("Regular", "Large"):
                size = "Regular"

            sugar = post.get("sugar", "Normal")
            if sugar not in SUGAR_LEVELS:
                sugar = "Normal"

            selected["size"] = size
            selected["extra_milk"] = checked("extra_milk")
            selected["sugar"] = sugar

    saved_options = request.session.get("cart_options", {})
    saved_options[key] = selected
    request.session["cart_options"] = saved_options
    request.session.modified = True

    return redirect("cart", table_id=table.table_number)
# =========================
# PLACE ORDER
# =========================

@require_POST
def place_order(request, table_id):
    table = get_object_or_404(Table, table_number=table_id, is_active=True)

    payment_method = request.POST.get("payment_method", "cash").lower()
    if payment_method not in ["cash", "upi"]:
        payment_method = "cash"

    lines, total = build_cart_lines(
        request.session.get("cart", {}),
        request.session.get("cart_options", {}),
    )

    if not lines:
        return redirect("cart", table_id=table.table_number)

    with transaction.atomic():
        order = Order.objects.create(
            table=table,
            total_amount=total,
            payment_method=payment_method,
            payment_status="unpaid",
        )

        for line in lines:
            customization = dict(line["selected"])

            # Save a snapshot of option names and prices, so later price
            # changes by the admin never alter old orders.
            if line["option_details"]:
                customization["option_details"] = line["option_details"]

            OrderItem.objects.create(
                order=order,
                menu_item=line["item"],
                quantity=line["quantity"],
                price=line["item"].price,
                customization=customization,
                customization_price=line["extra_price"],
            )

    request.session["cart"] = {}
    request.session["cart_options"] = {}

    order_ids = request.session.get("my_order_ids", [])
    if order.id not in order_ids:
        order_ids.append(order.id)

    request.session["my_order_ids"] = order_ids
    request.session["last_order_id"] = order.id
    request.session.modified = True

    return redirect(
        "order_success",
        table_id=table.table_number,
        order_id=order.id,
    )


# =========================
# ORDER SUCCESS / STATUS
# =========================

def order_success(request, table_id, order_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    order = get_object_or_404(
        Order,
        id=order_id,
        table=table
    )

    return render(
        request,
        "cafeapp/order_success.html",
        {"table": table, "order": order}
    )


# =========================
# ADMIN DASHBOARD
# =========================

@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_dashboard(request):

    # Analytics imports
    from .analytics import (
        get_analytics_date_range,
        get_sales_summary,
        get_best_selling_products,
        get_daily_sales,
    )

    # Existing order statistics
    pending_orders = Order.objects.filter(status="pending").count()
    preparing_orders = Order.objects.filter(status="preparing").count()
    ready_orders = Order.objects.filter(status="ready").count()
    completed_orders = Order.objects.filter(status="completed").count()

    # Existing recent orders
    recent_orders = Order.objects.select_related(
        "table"
    ).order_by("-order_time")[:10]

    # Today's date range
    start_datetime, end_datetime = get_analytics_date_range("today")

    # Today's sales summary
    sales_summary = get_sales_summary(
        start_datetime,
        end_datetime
    )

    # Today's top-selling products
    best_selling_products = get_best_selling_products(
        start_datetime,
        end_datetime,
        limit=5
    )

    # Today's sales chart data
    daily_sales = get_daily_sales(
        start_datetime,
        end_datetime
    )

    # Dashboard context
    context = {
        # Existing dashboard data
        "pending_orders": pending_orders,
        "preparing_orders": preparing_orders,
        "ready_orders": ready_orders,
        "completed_orders": completed_orders,
        "recent_orders": recent_orders,

        # Analytics data
        "sales_summary": sales_summary,
        "best_selling_products": best_selling_products,
        "daily_sales": daily_sales,
    }

    return render(
        request,
        "cafeapp/admin_dashboard.html",
        context
    )

# views.py
from django.shortcuts import get_object_or_404, render
from .models import Order

def admin_order_bill(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    return render(request, 'cafeapp/order_bill.html', {'order': order})

def admin_orders(request):
    if request.method == "POST":
        order_id = request.POST.get("order_id")
        new_status = request.POST.get("status")

        valid_statuses = [
            "pending", "preparing", "ready",
            "completed", "cancelled"
        ]

        if new_status in valid_statuses:
            order = get_object_or_404(Order, id=order_id)
            order.status = new_status
            order.save()

        return redirect("admin_orders")

    status_filter = request.GET.get("status")

    orders = Order.objects.select_related(
        "table"
    ).order_by("-order_time")

    valid_statuses = [
        "pending", "preparing", "ready",
        "completed", "cancelled"
    ]

    if status_filter in valid_statuses:
        orders = orders.filter(status=status_filter)

    return render(
        request,
        "cafeapp/admin_orders.html",
        {
            "orders": orders,
            "status_filter": status_filter,
        }
    )


def admin_order_detail(request, order_id):
    order = get_object_or_404(Order, id=order_id)

    if request.method == "POST":
        new_status = request.POST.get("status")

        valid_statuses = [
            "pending", "preparing", "ready",
            "completed", "cancelled"
        ]

        if new_status in valid_statuses:
            order.status = new_status
            order.save()

        return redirect("admin_order_detail", order_id=order.id)

    return render(
        request,
        "cafeapp/admin_order_detail.html",
        {"order": order}
    )


# =========================
# ADMIN MENU MANAGEMENT
# =========================

def admin_menu(request):
    menu_items = MenuItem.objects.select_related(
        "category"
    ).order_by("category__name", "name")

    return render(
        request,
        "cafeapp/admin_menu.html",
        {"menu_items": menu_items}
    )


def admin_add_menu(request):
    categories = Category.objects.all().order_by("name")

    if request.method == "POST":
        category_id = request.POST.get("category")

        category = get_object_or_404(Category, id=category_id)

        MenuItem.objects.create(
            category=category,
            name=request.POST.get("name"),
            description=request.POST.get("description"),
            price=request.POST.get("price"),
            image=request.FILES.get("image"),
            is_available=request.POST.get("is_available") == "on",
            is_veg=request.POST.get("food_type", "veg") == "veg",
            is_bestseller=request.POST.get("is_bestseller") == "on",
        )

        return redirect("admin_menu")

    return render(
        request,
        "cafeapp/admin_add_menu.html",
        {"categories": categories}
    )


def admin_edit_menu(request, item_id):
    item = get_object_or_404(MenuItem, id=item_id)
    categories = Category.objects.all().order_by("name")

    if request.method == "POST":
        category_id = request.POST.get("category")
        item.category = get_object_or_404(Category, id=category_id)
        item.name = request.POST.get("name")
        item.description = request.POST.get("description")
        item.price = request.POST.get("price")
        item.is_available = request.POST.get("is_available") == "on"
        item.is_veg = request.POST.get("food_type", "veg") == "veg"
        item.is_bestseller = request.POST.get("is_bestseller") == "on"

        image = request.FILES.get("image")
        if image:
            item.image = image

        item.save()
        return redirect("admin_menu")

    return render(
        request,
        "cafeapp/admin_edit_menu.html",
        {"item": item, "categories": categories}
    )


def admin_delete_menu(request, item_id):
    item = get_object_or_404(MenuItem, id=item_id)

    if request.method == "POST":
        item.delete()
        return redirect("admin_menu")

    return render(
        request,
        "cafeapp/admin_delete_menu.html",
        {"item": item}
    )



# =========================
# ADMIN ITEM CUSTOMIZATIONS
# =========================

def _parse_price(value):
    """Returns a valid non-negative Decimal, or None if the input is bad."""
    try:
        price = Decimal(str(value).strip() or "0")
    except InvalidOperation:
        return None

    if not price.is_finite() or price < 0 or price > Decimal("99999.99"):
        return None

    return price.quantize(Decimal("0.01"))


def _back_to_item(item_id):
    return redirect("admin_item_customizations", item_id=item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_item_customizations(request, item_id):
    item = get_object_or_404(MenuItem, id=item_id)
    groups = item.customization_groups.prefetch_related("options")

    return render(
        request,
        "cafeapp/admin_item_customizations.html",
        {"item": item, "groups": groups},
    )


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_add_group(request, item_id):
    item = get_object_or_404(MenuItem, id=item_id)

    name = request.POST.get("name", "").strip()[:100]
    choice_type = request.POST.get("choice_type", "multiple")

    if choice_type not in ("single", "multiple"):
        choice_type = "multiple"

    if name:
        last = item.customization_groups.order_by("-order").first()

        CustomizationGroup.objects.create(
            menu_item=item,
            name=name,
            choice_type=choice_type,
            is_required=request.POST.get("is_required") == "on",
            order=(last.order + 1) if last else 0,
        )

    return _back_to_item(item.id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_toggle_group(request, group_id):
    group = get_object_or_404(CustomizationGroup, id=group_id)
    group.is_active = not group.is_active
    group.save(update_fields=["is_active"])
    return _back_to_item(group.menu_item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_delete_group(request, group_id):
    group = get_object_or_404(CustomizationGroup, id=group_id)
    item_id = group.menu_item_id
    group.delete()
    return _back_to_item(item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_add_option(request, group_id):
    group = get_object_or_404(CustomizationGroup, id=group_id)

    name = request.POST.get("name", "").strip()[:100]
    price = _parse_price(request.POST.get("extra_price"))
    is_default = request.POST.get("is_default") == "on"

    if name and price is not None:
        # A "choose one" group can only have one default option.
        if is_default and group.choice_type == "single":
            group.options.update(is_default=False)

        last = group.options.order_by("-order").first()

        CustomizationOption.objects.create(
            group=group,
            name=name,
            extra_price=price,
            is_default=is_default,
            order=(last.order + 1) if last else 0,
        )

    return _back_to_item(group.menu_item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_update_option(request, option_id):
    option = get_object_or_404(
        CustomizationOption.objects.select_related("group"),
        id=option_id,
    )

    name = request.POST.get("name", "").strip()[:100]
    price = _parse_price(request.POST.get("extra_price"))
    is_default = request.POST.get("is_default") == "on"

    if name and price is not None:
        if is_default and option.group.choice_type == "single":
            option.group.options.exclude(id=option.id).update(is_default=False)

        option.name = name
        option.extra_price = price
        option.is_default = is_default
        option.save()

    return _back_to_item(option.group.menu_item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_toggle_option(request, option_id):
    option = get_object_or_404(
        CustomizationOption.objects.select_related("group"),
        id=option_id,
    )
    option.is_active = not option.is_active
    option.save(update_fields=["is_active"])
    return _back_to_item(option.group.menu_item_id)


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_delete_option(request, option_id):
    option = get_object_or_404(
        CustomizationOption.objects.select_related("group"),
        id=option_id,
    )
    item_id = option.group.menu_item_id
    option.delete()
    return _back_to_item(item_id)



# =========================
# ADMIN CATEGORY MANAGEMENT
# =========================

VALID_LAYOUTS = ("auto", "list", "grid", "big")


def _category_extras(request):
    layout = request.POST.get("layout", "auto")

    if layout not in VALID_LAYOUTS:
        layout = "auto"

    try:
        order = int(request.POST.get("order") or 0)
    except (ValueError, TypeError):
        order = 0

    return layout, order


def admin_categories(request):
    categories = Category.objects.all().order_by("name")

    return render(
        request,
        "cafeapp/admin_categories.html",
        {"categories": categories}
    )


def admin_add_category(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        layout, order = _category_extras(request)

        if name:
            Category.objects.create(
                name=name,
                image=request.FILES.get("image"),
                layout=layout,
                order=order,
            )

        return redirect("admin_categories")

    return render(request, "cafeapp/admin_add_category.html")


def admin_edit_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        layout, order = _category_extras(request)
        image = request.FILES.get("image")

        if name:
            category.name = name
            category.layout = layout
            category.order = order

            if image:
                category.image = image

            category.save()

        return redirect("admin_categories")

    return render(
        request,
        "cafeapp/admin_edit_category.html",
        {"category": category}
    )


def admin_delete_category(request, category_id):
    category = get_object_or_404(Category, id=category_id)

    if request.method == "POST":
        category.delete()
        return redirect("admin_categories")

    return render(
        request,
        "cafeapp/admin_delete_category.html",
        {"category": category}
    )


# =========================
# ADMIN TABLE MANAGEMENT
# =========================

def admin_tables(request):
    tables = Table.objects.all().order_by("table_number")

    return render(
        request,
        "cafeapp/admin_tables.html",
        {"tables": tables}
    )


def admin_add_table(request):
    if request.method == "POST":
        table_number = request.POST.get("table_number")
        is_active = request.POST.get("is_active") == "on"

        if table_number:
            Table.objects.create(
                table_number=table_number,
                is_active=is_active,
            )

        return redirect("admin_tables")

    return render(request, "cafeapp/admin_add_table.html")


def admin_edit_table(request, table_id):
    table = get_object_or_404(Table, id=table_id)

    if request.method == "POST":
        table_number = request.POST.get("table_number")
        is_active = request.POST.get("is_active") == "on"

        if table_number:
            table.table_number = table_number
            table.is_active = is_active
            table.save()

        return redirect("admin_tables")

    return render(
        request,
        "cafeapp/admin_edit_table.html",
        {"table": table}
    )


# =========================
# QR CODE GENERATION
# =========================

def admin_qr_codes(request):
    tables = Table.objects.all().order_by("table_number")

    return render(
        request,
        "cafeapp/admin_qr_codes.html",
        {"tables": tables}
    )


def admin_generate_qr(request, table_id):
    table = get_object_or_404(Table, id=table_id)

    menu_url = request.build_absolute_uri(
        reverse("menu", args=[table.table_number])
    )

    qr_image = qrcode.make(menu_url)
    buffer = BytesIO()
    qr_image.save(buffer, format="PNG")
    buffer.seek(0)

    return HttpResponse(
        buffer.getvalue(),
        content_type="image/png"
    )


# =========================
# NEW ORDER CHECK
# =========================
@login_required
@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_new_orders(request):
    last_order_id = request.GET.get("last_order_id", 0)

    try:
        last_order_id = int(last_order_id)
    except (TypeError, ValueError):
        last_order_id = 0

    new_order = (
        Order.objects
        .select_related("table")
        .filter(id__gt=last_order_id)
        .order_by("id")
        .first()
    )

    if new_order:
        return JsonResponse({
            "new_order": True,
            "order_id": new_order.id,
            "table_number": new_order.table.table_number,
            "total_amount": str(new_order.total_amount),
        })

    return JsonResponse({"new_order": False})
# =========================
# ACCEPT ORDER (from notification popup)
# =========================

@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_accept_order(request):
    order = get_object_or_404(Order, id=request.POST.get("order_id"))

    if order.status == "pending":
        order.status = "preparing"
        order.save()

    return JsonResponse({
        "success": True,
        "status": order.status,
    })


# =========================
# ADMIN BANNERS
# =========================

@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_banners(request):
    if request.method == "POST":
        title = request.POST.get("title", "").strip()

        if title:
            try:
                order = int(request.POST.get("order") or 0)
            except (ValueError, TypeError):
                order = 0

            Banner.objects.create(
                title=title,
                subtitle=request.POST.get("subtitle", "").strip(),
                tag=request.POST.get("tag", "").strip(),
                image=request.FILES.get("image"),
                order=order,
                is_active=request.POST.get("is_active") == "on",
            )

        return redirect("admin_banners")

    return render(
        request,
        "cafeapp/admin_banners.html",
        {"banners": Banner.objects.all()}
    )


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_banner_toggle(request, banner_id):
    banner = get_object_or_404(Banner, id=banner_id)
    banner.is_active = not banner.is_active
    banner.save()
    return redirect("admin_banners")


@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_banner_delete(request, banner_id):
    banner = get_object_or_404(Banner, id=banner_id)
    banner.delete()
    return redirect("admin_banners")


# =========================
# CUSTOMER: MY ORDERS
# =========================

def my_orders(request, table_id):
    table = get_object_or_404(
        Table,
        table_number=table_id,
        is_active=True
    )

    order_ids = request.session.get("my_order_ids", [])

    orders = (
        Order.objects
        .filter(
            table=table,
            id__in=order_ids
        )
        .exclude(
            status__in=["completed", "cancelled"]
        )
        .prefetch_related("items__menu_item")
        .order_by("-order_time")
    )

    return render(
        request,
        "cafeapp/my_orders.html",
        {
            "table": table,
            "orders": orders,
        }
    )

# =====================================================
# LIVE TABLE MAP: add this block to the end of views.py
# =====================================================
#
# 3) In urls.py, add these three paths (keep your own URL style):
#        path("admin-table-map/", views.admin_table_map, name="admin_table_map"),
#        path("admin-table-map/status/", views.admin_table_status, name="admin_table_status"),
#        path("admin-table-map/action/", views.admin_table_action, name="admin_table_action"),
#
# 4) Put admin_table_map.html in templates/cafeapp/ (next to admin_menu.html).
# =====================================================


# =========================
# LIVE TABLE MAP
# =========================
import json
# Orders that still occupy a table.
ACTIVE_ORDER_STATUSES = ["pending", "preparing", "ready"]

# Order status in the database -> colour state on the map.
MAP_STATE = {
    "pending": "new",          # red, waiting for Accept
    "preparing": "preparing",  # orange
    "ready": "served",         # green
}

# If a table has several active orders, show the most urgent one.
MAP_PRIORITY = {"new": 3, "preparing": 2, "served": 1}


@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_table_map(request):
    return render(request, "cafeapp/admin_table_map.html")

import re

def map_id(table):
    raw = str(table.table_number).strip().upper()
    m = re.search(r"\d+", raw)
    if not m:
        return raw
    num = str(int(m.group()))
    if raw.startswith("S") or "SNOOKER" in raw:
        return "S" + num
    return "T" + num

@never_cache
@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_table_status(request):
    """JSON used by the map. Tables with no active order are left out (shown as free)."""
    orders = (
        Order.objects
        .select_related("table")
        .prefetch_related("items")
        .filter(status__in=ACTIVE_ORDER_STATUSES)
        .order_by("order_time")
    )

    tables = {}

    for order in orders:
        key = map_id(order.table)          # "1" -> "T1"
        state = MAP_STATE[order.status]

        row = tables.setdefault(key, {
            "table": key,
            "status": state,
            "items": 0,
            "total": Decimal("0"),
            "since": order.order_time.isoformat(),
        })

        if MAP_PRIORITY[state] > MAP_PRIORITY[row["status"]]:
            row["status"] = state

        row["items"] += sum(item.quantity for item in order.items.all())
        row["total"] += order.total_amount

    for row in tables.values():
        row["total"] = float(row["total"])

    return JsonResponse({"tables": list(tables.values())})
  
@user_passes_test(is_admin_user, login_url="/admin-login/")
@require_POST
def admin_table_action(request):
    """Body: {"table": "T3", "status": "pending|preparing|ready|completed|cancelled"}"""
    try:
        data = json.loads(request.body or "{}")
    except ValueError:
        return JsonResponse({"success": False, "error": "Bad request."}, status=400)

    code = str(data.get("table", "")).strip().upper()
    action = data.get("status")

    ALLOWED = {"pending", "preparing", "ready", "completed", "cancelled"}

    if not code or action not in ALLOWED:
        return JsonResponse({"success": False, "error": "Bad request."}, status=400)

    active = Order.objects.filter(
        status__in=ACTIVE_ORDER_STATUSES
    ).select_related("table")

    updated = 0
    for order in active:
        if map_id(order.table) == code and order.status != action:
            order.status = action
            order.save()
            updated += 1

    return JsonResponse({"success": True, "updated": updated})



import calendar
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

ORDER_STATUSES = [
    ("pending", "Pending"),
    ("preparing", "Preparing"),
    ("ready", "Ready"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
]

# Money for one order line = quantity x (item price + customization extra).
# ADJUST: if customization_price already holds the TOTAL extra for the line
# (not per piece), use  F("quantity") * F("price") + F("customization_price")
LINE_TOTAL = ExpressionWrapper(
    F("quantity") * (F("price") + F("customization_price")),
    output_field=DecimalField(max_digits=14, decimal_places=2),
)


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _resolve_period(request):
    """Returns (period_key, start_date, end_date, label). End date is inclusive."""
    today = timezone.localdate()
    period = request.GET.get("period", "month")

    start, end, label = today.replace(day=1), today, "This month"

    if period == "today":
        start = end = today
        label = "Today"

    elif period == "yesterday":
        start = end = today - timedelta(days=1)
        label = "Yesterday"

    elif period == "7days":
        start = today - timedelta(days=6)
        label = "Last 7 days"

    elif period == "30days":
        start = today - timedelta(days=29)
        label = "Last 30 days"

    elif period == "lastmonth":
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
        label = end.strftime("%B %Y")

    elif period == "year":
        start = date(today.year, 1, 1)
        label = "This year (%d)" % today.year

    elif period == "pickmonth":
        try:
            y, m = [int(p) for p in request.GET.get("month", "").split("-")]
            start = date(y, m, 1)
            end = date(y, m, calendar.monthrange(y, m)[1])
            label = start.strftime("%B %Y")
        except (ValueError, TypeError):
            period = "month"

    elif period == "pickyear":
        try:
            y = int(request.GET.get("year", ""))
            start, end = date(y, 1, 1), date(y, 12, 31)
            label = "Year %d" % y
        except (ValueError, TypeError):
            period = "month"

    elif period == "custom":
        s = _parse_date(request.GET.get("from"))
        e = _parse_date(request.GET.get("to"))
        if s and e:
            if s > e:
                s, e = e, s
            start, end = s, e
            label = "%s to %s" % (s.strftime("%d %b %Y"), e.strftime("%d %b %Y"))
        else:
            period = "month"

    elif period != "month":
        period = "month"

    return period, start, end, label


def _day_bounds(start, end):
    """Start (inclusive) and end (exclusive) datetimes for a date range."""
    s = datetime.combine(start, time.min)
    e = datetime.combine(end + timedelta(days=1), time.min)
    if settings.USE_TZ:
        tz = timezone.get_current_timezone()
        s, e = timezone.make_aware(s, tz), timezone.make_aware(e, tz)
    return s, e


def _income(start, end):
    s, e = _day_bounds(start, end)
    total = (
        Order.objects.filter(status="completed", order_time__gte=s, order_time__lt=e)
        .aggregate(t=Sum("total_amount"))["t"]
    )
    return total or Decimal("0")


@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_analytics(request):
    today = timezone.localdate()
    period, start, end, label = _resolve_period(request)
    start_dt, end_dt = _day_bounds(start, end)

    orders = Order.objects.filter(order_time__gte=start_dt, order_time__lt=end_dt)
    completed = orders.filter(status="completed")

    # ---------- headline numbers ----------
    income = completed.aggregate(t=Sum("total_amount"))["t"] or Decimal("0")
    total_orders = orders.count()
    completed_count = completed.count()
    cancelled_count = orders.filter(status="cancelled").count()
    in_progress = orders.filter(status__in=["pending", "preparing", "ready"]).count()
    avg_order = (income / completed_count) if completed_count else Decimal("0")

    # compare with the previous period of the same length
    span = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span - 1)
    prev_income = _income(prev_start, prev_end)
    change_pct = None
    if prev_income > 0:
        change_pct = round(float((income - prev_income) / prev_income * 100), 1)

    # ---------- income trend (daily, or monthly for long periods) ----------
    labels, income_series, order_series = [], [], []

    if span <= 62:
        rows = (
            completed.annotate(d=TruncDate("order_time")).values("d")
            .annotate(total=Sum("total_amount"), n=Count("id"))
        )
        by_day = {r["d"]: r for r in rows}
        for i in range(span):
            d = start + timedelta(days=i)
            r = by_day.get(d)
            labels.append(d.strftime("%d %b"))
            income_series.append(float(r["total"]) if r else 0)
            order_series.append(r["n"] if r else 0)
    else:
        rows = (
            completed.annotate(m=TruncMonth("order_time")).values("m")
            .annotate(total=Sum("total_amount"), n=Count("id"))
        )
        by_month = {(r["m"].year, r["m"].month): r for r in rows}
        y, m = start.year, start.month
        while (y, m) <= (end.year, end.month):
            r = by_month.get((y, m))
            labels.append(date(y, m, 1).strftime("%b %Y"))
            income_series.append(float(r["total"]) if r else 0)
            order_series.append(r["n"] if r else 0)
            m += 1
            if m > 12:
                y, m = y + 1, 1

    chart = {"labels": labels, "income": income_series, "orders": order_series}

    # ---------- orders by status ----------
    counts = {r["status"]: r["c"] for r in orders.values("status").annotate(c=Count("id"))}
    status_rows = [
        {
            "key": key,
            "label": text,
            "count": counts.get(key, 0),
            "pct": round(counts.get(key, 0) * 100 / total_orders) if total_orders else 0,
        }
        for key, text in ORDER_STATUSES
    ]

    # ---------- payment methods (completed orders) ----------
    payment_rows = list(
        completed.values("payment_method")
        .annotate(n=Count("id"), total=Sum("total_amount"))
        .order_by("-total")
    )

    # ---------- product sales (completed orders only) ----------
    items = OrderItem.objects.filter(
        order__status="completed",
        order__order_time__gte=start_dt,
        order__order_time__lt=end_dt,
    )

    product_stats = (
        items.values("menu_item_id", "menu_item__name", "menu_item__category__name")
        .annotate(qty=Sum("quantity"), revenue=Sum(LINE_TOTAL))
    )

    top_products = list(product_stats.order_by("-qty", "-revenue")[:10])
    top_max = top_products[0]["qty"] if top_products else 0
    for p in top_products:
        p["pct"] = round(p["qty"] * 100 / top_max) if top_max else 0

    slow_products = list(product_stats.order_by("qty", "revenue")[:5])

    category_sales = list(
        items.values("menu_item__category__name")
        .annotate(qty=Sum("quantity"), revenue=Sum(LINE_TOTAL))
        .order_by("-revenue")
    )

    # menu items with NO sale in this period
    sold_ids = set(items.values_list("menu_item_id", flat=True))
    unsold_products = list(
        MenuItem.objects.select_related("category")
        .exclude(id__in=sold_ids)
        .order_by("category__name", "name")
    )

    # ---------- form helpers ----------
    first_order = Order.objects.order_by("order_time").values_list("order_time", flat=True).first()
    first_year = first_order.year if first_order else today.year
    years = list(range(today.year, first_year - 1, -1))

    context = {
        "period": period,
        "label": label,
        "start": start,
        "end": end,
        "income": income,
        "prev_income": prev_income,
        "change_pct": change_pct,
        "total_orders": total_orders,
        "completed_count": completed_count,
        "cancelled_count": cancelled_count,
        "in_progress": in_progress,
        "avg_order": avg_order,
        "chart": chart,
        "status_rows": status_rows,
        "payment_rows": payment_rows,
        "top_products": top_products,
        "slow_products": slow_products,
        "category_sales": category_sales,
        "unsold_products": unsold_products,
        "years": years,
        "sel_month": request.GET.get("month") or today.strftime("%Y-%m"),
        "sel_year": request.GET.get("year") or str(today.year),
        "sel_from": request.GET.get("from") or start.isoformat(),
        "sel_to": request.GET.get("to") or end.isoformat(),
    }

    return render(request, "cafeapp/admin_analytics.html", context)

import calendar
import csv
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import user_passes_test
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

IST = ZoneInfo("Asia/Kolkata")

ORDER_STATUSES = [
    ("pending", "Pending"),
    ("preparing", "Preparing"),
    ("ready", "Ready"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
]

# Money for one order line = (base price + customization extra) x quantity.
LINE_TOTAL = ExpressionWrapper(
    F("quantity") * (F("price") + F("customization_price")),
    output_field=DecimalField(max_digits=14, decimal_places=2),
)

CUSTOM_TOTAL = ExpressionWrapper(
    F("quantity") * F("customization_price"),
    output_field=DecimalField(max_digits=14, decimal_places=2),
)


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _resolve_period(request):
    """Returns (period_key, start_date, end_date, label) in Asia/Kolkata."""
    today = timezone.localdate(timezone=IST)
    period = request.GET.get("period", "month")

    start, end, label = today.replace(day=1), today, "This Month"

    if period == "today":
        start = end = today
        label = "Today"

    elif period == "yesterday":
        start = end = today - timedelta(days=1)
        label = "Yesterday"

    elif period == "7days":
        start = today - timedelta(days=6)
        label = "Last 7 Days"

    elif period == "30days":
        start = today - timedelta(days=29)
        label = "Last 30 Days"

    elif period == "lastmonth":
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
        label = end.strftime("%B %Y")

    elif period == "year":
        start = date(today.year, 1, 1)
        label = f"This Year ({today.year})"

    elif period == "pickmonth":
        try:
            y, m = [int(p) for p in request.GET.get("month", "").split("-")]
            start = date(y, m, 1)
            end = date(y, m, calendar.monthrange(y, m)[1])
            label = start.strftime("%B %Y")
        except (ValueError, TypeError):
            period = "month"

    elif period == "pickyear":
        try:
            y = int(request.GET.get("year", ""))
            start, end = date(y, 1, 1), date(y, 12, 31)
            label = f"Year {y}"
        except (ValueError, TypeError):
            period = "month"

    elif period == "custom":
        s = _parse_date(request.GET.get("from"))
        e = _parse_date(request.GET.get("to"))
        if s and e:
            if s > e:
                s, e = e, s
            start, end = s, e
            label = f"{s.strftime('%d %b %Y')} to {e.strftime('%d %b %Y')}"
        else:
            period = "month"

    elif period != "month":
        period = "month"

    return period, start, end, label


def _day_bounds(start, end):
    """Aware start (inclusive) and end (exclusive) datetimes in Asia/Kolkata."""
    s = timezone.make_aware(datetime.combine(start, time.min), IST)
    e = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), IST)
    return s, e


def _pct_change(current, previous):
    if previous is None or previous == 0:
        return None
    return round(float((Decimal(current) - Decimal(previous)) / Decimal(previous) * 100), 1)


def _period_kpis(start_dt, end_dt):
    """Computes headline metrics from ORM aggregates for a datetime window."""
    orders_qs = Order.objects.filter(order_time__gte=start_dt, order_time__lt=end_dt)
    completed_qs = orders_qs.filter(status="completed")
    items_qs = OrderItem.objects.filter(
        order__status="completed",
        order__order_time__gte=start_dt,
        order__order_time__lt=end_dt,
    )

    completed_agg = completed_qs.aggregate(
        income=Sum("total_amount"),
        count=Count("id"),
    )
    items_agg = items_qs.aggregate(
        line_income=Sum(LINE_TOTAL),
        qty=Sum("quantity"),
    )

    income = items_agg["line_income"] or completed_agg["income"] or Decimal("0.00")
    completed_count = completed_agg["count"] or 0
    cancelled_count = orders_qs.filter(status="cancelled").count()
    items_sold = items_agg["qty"] or 0
    avg_order = (income / completed_count) if completed_count else Decimal("0.00")

    return {
        "orders_qs": orders_qs,
        "completed_qs": completed_qs,
        "items_qs": items_qs,
        "total_orders": orders_qs.count(),
        "income": income,
        "completed_count": completed_count,
        "cancelled_count": cancelled_count,
        "avg_order": avg_order,
        "items_sold": items_sold,
    }


def _build_customization_stats(items_qs):
    """
    Aggregates most chosen customization options and extra income from
    completed OrderItems, supporting both admin-defined option_details
    and legacy hard-coded customization rules.
    """
    stats = {}  # key -> {"label": str, "group": str, "count": int, "qty": int, "extra_income": Decimal}

    def add_stat(group_name, option_name, qty, unit_extra):
        key = f"{group_name}::{option_name}".lower()
        row = stats.setdefault(
            key,
            {
                "group": group_name,
                "name": option_name,
                "count": 0,
                "qty": 0,
                "extra_income": Decimal("0.00"),
            },
        )
        row["count"] += 1
        row["qty"] += qty
        row["extra_income"] += Decimal(unit_extra) * qty

    for item in items_qs.select_related("menu_item", "menu_item__category"):
        custom = item.customization or {}
        if not isinstance(custom, dict) or not custom:
            continue

        qty = item.quantity or 0
        if qty <= 0:
            continue

        option_details = custom.get("option_details")
        if isinstance(option_details, list) and option_details:
            for opt in option_details:
                if not isinstance(opt, dict):
                    continue
                name = str(opt.get("name", "")).strip()
                group = str(opt.get("group", "Option")).strip() or "Option"
                try:
                    price = Decimal(str(opt.get("price", "0") or "0"))
                except Exception:
                    price = Decimal("0.00")
                if name:
                    add_stat(group, name, qty, price)
            continue

        # Legacy customization format fallback
        config = get_customization_config(item.menu_item)
        ctype = config.get("type")

        if ctype == "pizza":
            size = custom.get("size", "Regular")
            if size in config["sizes"]:
                add_stat("Size", size, qty, config["sizes"][size])
            if custom.get("extra_cheese"):
                add_stat("Add-on", "Extra Cheese", qty, config["cheese_price"])
            toppings = custom.get("toppings") or []
            if toppings:
                add_stat("Toppings", ", ".join(str(t) for t in toppings), qty, config["toppings_price"])
            if custom.get("spicy"):
                add_stat("Spice", str(custom["spicy"]), qty, Decimal("0.00"))

        elif ctype == "burger":
            if custom.get("extra_cheese"):
                add_stat("Add-on", "Extra Cheese", qty, config["cheese_price"])
            if custom.get("spicy"):
                add_stat("Spice", str(custom["spicy"]), qty, Decimal("0.00"))

        elif ctype == "drink":
            size = custom.get("size", "Regular")
            if size in ("Regular", "Large"):
                unit_extra = config["large_price"] if size == "Large" else Decimal("0.00")
                add_stat("Size", size, qty, unit_extra)
            if custom.get("extra_milk"):
                add_stat("Add-on", "Extra Milk", qty, config["extra_milk_price"])
            if custom.get("sugar"):
                add_stat("Sugar", str(custom["sugar"]), qty, Decimal("0.00"))

    ranked = sorted(
        stats.values(),
        key=lambda r: (-r["qty"], -r["extra_income"], r["name"]),
    )
    return ranked


def _csv_safe(val):
    if isinstance(val, str) and val.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + val
    return val


def _export_analytics_csv(ctx):
    filename = f"cafe_analytics_{ctx['start'].isoformat()}_to_{ctx['end'].isoformat()}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")  # UTF-8 BOM for clean Excel rendering

    writer = csv.writer(response)
    writer.writerow(["Cafe Analytics Report", ctx["label"]])
    writer.writerow(["Date Range (IST)", f"{ctx['start']} to {ctx['end']}"])
    writer.writerow([])

    writer.writerow(["SUMMARY METRICS (Completed Orders Only for Income & Items)"])
    writer.writerow(["Metric", "Current Period", "Previous Period", "Change (%)"])
    for row in ctx["summary_cards"]:
        pct = f"{row['pct']}%" if row["pct"] is not None else "N/A"
        writer.writerow([row["title"], row["display"], row["prev_display"], pct])
    writer.writerow([])

    writer.writerow(["ORDER STATUS BREAKDOWN"])
    writer.writerow(["Status", "Orders", "Share (%)"])
    for s in ctx["status_rows"]:
        writer.writerow([s["label"], s["count"], f"{s['pct']}%"])
    writer.writerow([])

    writer.writerow(["INCOME BY DAY"])
    writer.writerow(["Date", "Completed Orders", "Income (INR)"])
    for lbl, inc, ord_c in zip(
        ctx["charts"]["day"]["labels"],
        ctx["charts"]["day"]["income"],
        ctx["charts"]["day"]["orders"],
    ):
        writer.writerow([lbl, ord_c, f"{inc:.2f}"])
    writer.writerow([])

    writer.writerow(["INCOME BY MONTH"])
    writer.writerow(["Month", "Completed Orders", "Income (INR)"])
    for lbl, inc, ord_c in zip(
        ctx["charts"]["month"]["labels"],
        ctx["charts"]["month"]["income"],
        ctx["charts"]["month"]["orders"],
    ):
        writer.writerow([lbl, ord_c, f"{inc:.2f}"])
    writer.writerow([])

    writer.writerow(["INCOME BY YEAR"])
    writer.writerow(["Year", "Completed Orders", "Income (INR)"])
    for lbl, inc, ord_c in zip(
        ctx["charts"]["year"]["labels"],
        ctx["charts"]["year"]["income"],
        ctx["charts"]["year"]["orders"],
    ):
        writer.writerow([lbl, ord_c, f"{inc:.2f}"])
    writer.writerow([])

    writer.writerow(["TOP 10 MOST SOLD PRODUCTS"])
    writer.writerow(["Product", "Category", "Quantity Sold", "Income (INR)"])
    for p in ctx["top_products"]:
        writer.writerow([
            _csv_safe(p["menu_item__name"]),
            _csv_safe(p["menu_item__category__name"] or "Uncategorized"),
            p["qty"],
            f"{p['revenue']:.2f}",
        ])
    writer.writerow([])

    writer.writerow(["LEAST SOLD PRODUCTS"])
    writer.writerow(["Product", "Category", "Quantity Sold", "Income (INR)"])
    for p in ctx["slow_products"]:
        writer.writerow([
            _csv_safe(p["menu_item__name"]),
            _csv_safe(p["menu_item__category__name"] or "Uncategorized"),
            p["qty"],
            f"{p['revenue']:.2f}",
        ])
    writer.writerow([])

    writer.writerow(["PRODUCTS WITH NO SALES"])
    writer.writerow(["Product", "Category", "Price (INR)", "Available"])
    for p in ctx["unsold_products"]:
        writer.writerow([
            _csv_safe(p.name),
            _csv_safe(p.category.name if p.category else "Uncategorized"),
            f"{p.price:.2f}",
            "Yes" if p.is_available else "No",
        ])
    writer.writerow([])

    writer.writerow(["CATEGORY PERFORMANCE"])
    writer.writerow(["Category", "Quantity Sold", "Income (INR)", "Share (%)"])
    for c in ctx["category_sales"]:
        writer.writerow([
            _csv_safe(c["menu_item__category__name"] or "Uncategorized"),
            c["qty"],
            f"{c['revenue']:.2f}",
            f"{c['pct']}%",
        ])
    writer.writerow([])

    writer.writerow(["PEAK HOURS (Asia/Kolkata)"])
    writer.writerow(["Hour", "Completed Orders", "Income (INR)"])
    for h in ctx["hourly_rows"]:
        writer.writerow([h["label"], h["orders"], f"{h['income']:.2f}"])
    writer.writerow([])

    writer.writerow(["PEAK DAYS OF WEEK (Asia/Kolkata)"])
    writer.writerow(["Day", "Completed Orders", "Income (INR)"])
    for d in ctx["weekday_rows"]:
        writer.writerow([d["label"], d["orders"], f"{d['income']:.2f}"])
    writer.writerow([])

    writer.writerow(["TABLE PERFORMANCE"])
    writer.writerow(["Table", "Completed Orders", "Income (INR)", "Share (%)"])
    for t in ctx["table_sales"]:
        writer.writerow([
            f"Table {t['table__table_number']}",
            t["orders"],
            f"{t['revenue']:.2f}",
            f"{t['pct']}%",
        ])
    writer.writerow([])

    writer.writerow(["CUSTOMIZATIONS"])
    writer.writerow(["Group", "Option", "Times Ordered", "Total Units", "Extra Income (INR)"])
    for c in ctx["custom_options"]:
        writer.writerow([
            _csv_safe(c["group"]),
            _csv_safe(c["name"]),
            c["count"],
            c["qty"],
            f"{c['extra_income']:.2f}",
        ])

    return response


@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_analytics(request):
    today = timezone.localdate(timezone=IST)
    period, start, end, label = _resolve_period(request)
    start_dt, end_dt = _day_bounds(start, end)

    curr = _period_kpis(start_dt, end_dt)

    # Equal-length previous period comparison
    span = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span - 1)
    prev_start_dt, prev_end_dt = _day_bounds(prev_start, prev_end)
    prev = _period_kpis(prev_start_dt, prev_end_dt)

    summary_cards = [
        {
            "key": "income",
            "title": "Total Income",
            "icon": "bi-currency-rupee",
            "display": f"₹{curr['income']:,.2f}",
            "prev_display": f"₹{prev['income']:,.2f}",
            "pct": _pct_change(curr["income"], prev["income"]),
            "inverse": False,
        },
        {
            "key": "completed",
            "title": "Completed Orders",
            "icon": "bi-check-circle-fill",
            "display": f"{curr['completed_count']:,}",
            "prev_display": f"{prev['completed_count']:,}",
            "pct": _pct_change(curr["completed_count"], prev["completed_count"]),
            "inverse": False,
        },
        {
            "key": "cancelled",
            "title": "Cancelled Orders",
            "icon": "bi-x-circle-fill",
            "display": f"{curr['cancelled_count']:,}",
            "prev_display": f"{prev['cancelled_count']:,}",
            "pct": _pct_change(curr["cancelled_count"], prev["cancelled_count"]),
            "inverse": True,
        },
        {
            "key": "avg",
            "title": "Avg Order Value",
            "icon": "bi-receipt-cutoff",
            "display": f"₹{curr['avg_order']:,.2f}",
            "prev_display": f"₹{prev['avg_order']:,.2f}",
            "pct": _pct_change(curr["avg_order"], prev["avg_order"]),
            "inverse": False,
        },
        {
            "key": "items",
            "title": "Total Items Sold",
            "icon": "bi-cup-hot-fill",
            "display": f"{curr['items_sold']:,}",
            "prev_display": f"{prev['items_sold']:,}",
            "pct": _pct_change(curr["items_sold"], prev["items_sold"]),
            "inverse": False,
        },
    ]

    # ---------- Time-series & peak time buckets in Asia/Kolkata ----------
    # Using localtime() in Python ensures identical behavior on MySQL and PostgreSQL.
    by_day = defaultdict(lambda: {"income": Decimal("0.00"), "orders": 0})
    by_month = defaultdict(lambda: {"income": Decimal("0.00"), "orders": 0})
    by_year = defaultdict(lambda: {"income": Decimal("0.00"), "orders": 0})
    by_hour = defaultdict(lambda: {"income": Decimal("0.00"), "orders": 0})
    by_weekday = defaultdict(lambda: {"income": Decimal("0.00"), "orders": 0})

    # Compute order-level revenue from OrderItem (base + extras) * qty to stay 100% consistent
    order_line_totals = dict(
        curr["items_qs"]
        .values("order_id")
        .annotate(t=Sum(LINE_TOTAL))
        .values_list("order_id", "t")
    )

    for oid, ot, total_amt in curr["completed_qs"].values_list("id", "order_time", "total_amount"):
        local_dt = timezone.localtime(ot, IST)
        amt = order_line_totals.get(oid)
        if amt is None:
            amt = total_amt or Decimal("0.00")

        d_key = local_dt.date()
        m_key = (local_dt.year, local_dt.month)
        y_key = local_dt.year

        by_day[d_key]["income"] += amt
        by_day[d_key]["orders"] += 1

        by_month[m_key]["income"] += amt
        by_month[m_key]["orders"] += 1

        by_year[y_key]["income"] += amt
        by_year[y_key]["orders"] += 1

        by_hour[local_dt.hour]["income"] += amt
        by_hour[local_dt.hour]["orders"] += 1

        by_weekday[local_dt.weekday()]["income"] += amt
        by_weekday[local_dt.weekday()]["orders"] += 1

    # Day series
    day_labels, day_income, day_orders = [], [], []
    day_fmt = "%d %b" if start.year == end.year else "%d %b %y"
    for i in range(span):
        d = start + timedelta(days=i)
        b = by_day[d]
        day_labels.append(d.strftime(day_fmt))
        day_income.append(float(b["income"]))
        day_orders.append(b["orders"])

    # Month series
    month_labels, month_income, month_orders = [], [], []
    y_cur, m_cur = start.year, start.month
    while (y_cur, m_cur) <= (end.year, end.month):
        b = by_month[(y_cur, m_cur)]
        month_labels.append(date(y_cur, m_cur, 1).strftime("%b %Y"))
        month_income.append(float(b["income"]))
        month_orders.append(b["orders"])
        m_cur += 1
        if m_cur > 12:
            y_cur += 1
            m_cur = 1

    # Year series
    year_labels, year_income, year_orders = [], [], []
    for yr in range(start.year, end.year + 1):
        b = by_year[yr]
        year_labels.append(str(yr))
        year_income.append(float(b["income"]))
        year_orders.append(b["orders"])

    charts = {
        "day": {"labels": day_labels, "income": day_income, "orders": day_orders},
        "month": {"labels": month_labels, "income": month_income, "orders": month_orders},
        "year": {"labels": year_labels, "income": year_income, "orders": year_orders},
        "default_granularity": "day" if span <= 62 else "month",
    }

    # ---------- Peak hours & days ----------
    hourly_rows = []
    for hr in range(24):
        b = by_hour[hr]
        hr_label = datetime(2000, 1, 1, hr).strftime("%I %p").lstrip("0")
        hourly_rows.append({
            "hour": hr,
            "label": hr_label,
            "orders": b["orders"],
            "income": float(b["income"]),
        })

    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekday_rows = []
    for wd in range(7):
        b = by_weekday[wd]
        weekday_rows.append({
            "weekday": wd,
            "label": weekday_names[wd],
            "orders": b["orders"],
            "income": float(b["income"]),
        })

    peak_hour = max(hourly_rows, key=lambda r: (r["orders"], r["income"])) if curr["completed_count"] else None
    peak_day = max(weekday_rows, key=lambda r: (r["orders"], r["income"])) if curr["completed_count"] else None

    charts["hours"] = {
        "labels": [r["label"] for r in hourly_rows],
        "orders": [r["orders"] for r in hourly_rows],
        "income": [r["income"] for r in hourly_rows],
    }
    charts["weekdays"] = {
        "labels": [r["label"] for r in weekday_rows],
        "orders": [r["orders"] for r in weekday_rows],
        "income": [r["income"] for r in weekday_rows],
    }

    # ---------- Order status counts ----------
    total_orders = curr["total_orders"]
    status_counts = {
        r["status"]: r["c"]
        for r in curr["orders_qs"].values("status").annotate(c=Count("id"))
    }
    status_rows = [
        {
            "key": key,
            "label": text,
            "count": status_counts.get(key, 0),
            "pct": round(status_counts.get(key, 0) * 100 / total_orders, 1) if total_orders else 0,
        }
        for key, text in ORDER_STATUSES
    ]
    charts["status"] = {
        "labels": [s["label"] for s in status_rows],
        "counts": [s["count"] for s in status_rows],
    }

    # ---------- Products (completed orders only) ----------
    product_stats = (
        curr["items_qs"]
        .values("menu_item_id", "menu_item__name", "menu_item__category__name")
        .annotate(qty=Sum("quantity"), revenue=Sum(LINE_TOTAL))
    )

    top_products = list(product_stats.order_by("-qty", "-revenue")[:10])
    top_max = top_products[0]["qty"] if top_products else 0
    for p in top_products:
        p["pct"] = round(p["qty"] * 100 / top_max) if top_max else 0

    slow_products = list(product_stats.order_by("qty", "revenue")[:10])

    sold_ids = set(curr["items_qs"].values_list("menu_item_id", flat=True))
    unsold_products = list(
        MenuItem.objects.select_related("category")
        .exclude(id__in=sold_ids)
        .order_by("category__name", "name")
    )

    # ---------- Categories (completed orders only) ----------
    category_sales = list(
        curr["items_qs"]
        .values("menu_item__category__name")
        .annotate(qty=Sum("quantity"), revenue=Sum(LINE_TOTAL))
        .order_by("-revenue", "-qty")
    )
    total_cat_rev = sum((c["revenue"] or Decimal("0.00")) for c in category_sales)
    for c in category_sales:
        rev = c["revenue"] or Decimal("0.00")
        c["pct"] = round(float(rev / total_cat_rev * 100), 1) if total_cat_rev else 0

    charts["categories"] = {
        "labels": [c["menu_item__category__name"] or "Uncategorized" for c in category_sales],
        "income": [float(c["revenue"] or 0) for c in category_sales],
        "qty": [c["qty"] or 0 for c in category_sales],
    }

    # ---------- Tables (completed orders only) ----------
    table_sales = list(
        curr["completed_qs"]
        .values("table__table_number")
        .annotate(orders=Count("id"), revenue=Sum("total_amount"))
        .order_by("-revenue", "table__table_number")
    )
    total_table_rev = sum((t["revenue"] or Decimal("0.00")) for t in table_sales)
    for t in table_sales:
        rev = t["revenue"] or Decimal("0.00")
        t["pct"] = round(float(rev / total_table_rev * 100), 1) if total_table_rev else 0

    # ---------- Customizations (completed orders only) ----------
    custom_total_income = (
        curr["items_qs"].aggregate(t=Sum(CUSTOM_TOTAL))["t"] or Decimal("0.00")
    )
    custom_options = _build_customization_stats(curr["items_qs"])
    custom_max_qty = custom_options[0]["qty"] if custom_options else 0
    for opt in custom_options:
        opt["pct"] = round(opt["qty"] * 100 / custom_max_qty) if custom_max_qty else 0

    context = {
        "period": period,
        "label": label,
        "start": start,
        "end": end,
        "prev_start": prev_start,
        "prev_end": prev_end,
        "total_orders": total_orders,
        "completed_count": curr["completed_count"],
        "summary_cards": summary_cards,
        "charts": charts,
        "status_rows": status_rows,
        "top_products": top_products,
        "slow_products": slow_products,
        "unsold_products": unsold_products,
        "category_sales": category_sales,
        "hourly_rows": hourly_rows,
        "weekday_rows": weekday_rows,
        "peak_hour": peak_hour,
        "peak_day": peak_day,
        "table_sales": table_sales,
        "custom_total_income": custom_total_income,
        "custom_options": custom_options,
        "sel_from": request.GET.get("from") or start.isoformat(),
        "sel_to": request.GET.get("to") or end.isoformat(),
        "generated_at": timezone.localtime(timezone.now(), IST),
    }

    if request.GET.get("export") == "csv":
        return _export_analytics_csv(context)

    return render(request, "cafeapp/admin_analytics.html", context)

from django.shortcuts import render, get_object_or_404

def category_items(request, table_number, category_id):
    table = get_object_or_404(Table, table_number=table_number)
    category = get_object_or_404(Category, id=category_id)
    items = category.menu_items.filter(is_available=True)
    cart_count = ...  # same way your menu view calculates it
    return render(request, "cafeapp/category_items.html", {
        "table": table,
        "category": category,
        "items": items,
        "cart_count": cart_count,
    })

from datetime import datetime

from django import forms
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Expense, Order
from .views import is_admin_user

admin_only = user_passes_test(is_admin_user, login_url="/admin-login/")

@user_passes_test(is_admin_user, login_url="/admin-login/")
def admin_manual_order(request):
    tables = Table.objects.filter(is_active=True).order_by("table_number")
    menu_items = (
        MenuItem.objects
        .filter(is_available=True)
        .select_related("category")
        .order_by("category__name", "name")
    )

    if request.method == "POST":
        table_id = request.POST.get("table_id")
        payment_method = request.POST.get("payment_method", "cash").lower()
        if payment_method not in ("cash", "upi"):
            payment_method = "cash"

        action = request.POST.get("action", "complete")
        is_complete = action == "complete"

        table = get_object_or_404(Table, id=table_id, is_active=True)

        item_ids = request.POST.getlist("item_id")
        quantities = request.POST.getlist("quantity")

        # Merge duplicate item selections and validate quantities
        merged_items = {}
        for raw_id, raw_qty in zip(item_ids, quantities):
            if not raw_id:
                continue
            try:
                iid = int(raw_id)
                qty = int(raw_qty)
            except (TypeError, ValueError):
                continue
            if qty > 0:
                merged_items[iid] = merged_items.get(iid, 0) + qty

        if not merged_items:
            return render(
                request,
                "cafeapp/admin_manual_order.html",
                {
                    "tables": tables,
                    "menu_items": menu_items,
                    "error": "Please select at least one menu item.",
                },
            )

        items_map = {
            m.id: m
            for m in MenuItem.objects.filter(id__in=merged_items.keys(), is_available=True)
        }

        if not items_map:
            return render(
                request,
                "cafeapp/admin_manual_order.html",
                {
                    "tables": tables,
                    "menu_items": menu_items,
                    "error": "Selected menu items are unavailable.",
                },
            )

        with transaction.atomic():
            total = Decimal("0.00")
            lines = []
            for iid, qty in merged_items.items():
                menu_item = items_map.get(iid)
                if not menu_item:
                    continue
                total += menu_item.price * qty
                lines.append((menu_item, qty))

            order = Order.objects.create(
                table=table,
                total_amount=total,
                status="completed" if is_complete else "pending",
                payment_status="paid" if is_complete else "unpaid",
                payment_method=payment_method,
                payment_verified_at=timezone.now() if is_complete else None,
            )

            for menu_item, qty in lines:
                OrderItem.objects.create(
                    order=order,
                    menu_item=menu_item,
                    quantity=qty,
                    price=menu_item.price,
                )

        return redirect("admin_dashboard")

    return render(
        request,
        "cafeapp/admin_manual_order.html",
        {
            "tables": tables,
            "menu_items": menu_items,
        },
    )

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from .models import Order  # adjust import as needed

@require_POST
def admin_order_delete(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    order.delete()
    messages.success(request, f"Order #{order_id} has been deleted.")
    return redirect("admin_orders")
