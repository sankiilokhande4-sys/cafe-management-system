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


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ["title", "category", "amount", "date", "payment_method", "note"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class BatchForm(forms.ModelForm):
    """Details entered once and shared by every item."""

    class Meta(ExpenseForm.Meta):
        fields = ["date", "category", "payment_method", "note"]


class ItemForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ["title", "amount"]
        labels = {"title": "Item name", "amount": "Price (₹)"}


ItemFormSet = forms.formset_factory(ItemForm, extra=0, min_num=1, validate_min=True)


def _month_url(day):
    return f"{reverse('admin_expenses')}?month={day:%Y-%m}"


@admin_only
def admin_expenses(request, expense_id=None):
    expense = get_object_or_404(Expense, id=expense_id) if expense_id else None
    data = request.POST or None
    items = None

    if expense:
        form = ExpenseForm(data, instance=expense)
        if request.method == "POST" and form.is_valid():
            return redirect(_month_url(form.save().date))
    else:
        form = BatchForm(data)
        items = ItemFormSet(data, prefix="items")
        if request.method == "POST":
            form_ok = form.is_valid()
            items_ok = items.is_valid()
            if form_ok and items_ok:
                Expense.objects.bulk_create([
                    Expense(**form.cleaned_data, **row)
                    for row in items.cleaned_data if row
                ])
                return redirect(_month_url(form.cleaned_data["date"]))

    try:
        default = expense.date if expense else timezone.localdate()
        month = datetime.strptime(request.GET.get("month", ""), "%Y-%m").date()
    except ValueError:
        month = default.replace(day=1)

    month_expenses = Expense.objects.filter(
        date__year=month.year, date__month=month.month
    )
    spent = month_expenses.aggregate(total=Sum("amount"))["total"] or 0

    income = (
        Order.objects.filter(
            payment_status="paid",
            order_time__year=month.year,
            order_time__month=month.month,
        )
        .exclude(status="cancelled")
        .aggregate(total=Sum("total_amount"))["total"]
        or 0
    )

    category = request.GET.get("category", "")
    rows = month_expenses.filter(category=category) if category else month_expenses

    return render(request, "cafeapp/admin_expenses.html", {
        "form": form,
        "items": items,
        "editing": expense,
        "expenses": rows,
        "categories": Expense.CATEGORY_CHOICES,
        "selected_category": category,
        "month": month.strftime("%Y-%m"),
        "income": income,
        "spent": spent,
        "profit": income - spent,
    })


@admin_only
@require_POST
def admin_delete_expense(request, expense_id):
    expense = get_object_or_404(Expense, id=expense_id)
    day = expense.date
    expense.delete()
    return redirect(_month_url(day))