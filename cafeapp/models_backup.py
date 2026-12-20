
from django.db import models
from django.utils import timezone


class Table(models.Model):
    table_number = models.PositiveIntegerField(unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Table {self.table_number}"


class Category(models.Model):
    LAYOUT_CHOICES = [
        ("auto", "Automatic"),
        ("list", "List card"),
        ("grid", "Grid card"),
        ("big", "Big card"),
    ]

    name = models.CharField(max_length=100)
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    layout = models.CharField(
        max_length=10,
        choices=LAYOUT_CHOICES,
        default="auto",
    )

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="menu_items",
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="menu/", blank=True, null=True)
    is_available = models.BooleanField(default=True)
    is_veg = models.BooleanField(default=True)
    is_bestseller = models.BooleanField(default=False)

    def __str__(self):
        return self.name

from django.core.validators import MinValueValidator


class CustomizationGroup(models.Model):
    CHOICE_TYPES = [
        ("single", "Choose one"),
        ("multiple", "Choose many"),
    ]

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="customization_groups",
    )
    name = models.CharField(max_length=100)
    choice_type = models.CharField(
        max_length=10,
        choices=CHOICE_TYPES,
        default="multiple",
    )
    is_required = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.menu_item.name} - {self.name}"


class CustomizationOption(models.Model):
    group = models.ForeignKey(
        CustomizationGroup,
        on_delete=models.CASCADE,
        related_name="options",
    )
    name = models.CharField(max_length=100)
    extra_price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    is_default = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.name} (+₹{self.extra_price})"


class Banner(models.Model):
    title = models.CharField(max_length=80)
    subtitle = models.CharField(max_length=120, blank=True)
    tag = models.CharField(max_length=30, blank=True)
    image = models.ImageField(upload_to="banners/", blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.title


class Order(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("preparing", "Preparing"),
        ("ready", "Ready"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("unpaid", "Unpaid"),
        ("paid", "Paid"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("cash", "Cash"),
        ("upi", "UPI"),
    ]

    table = models.ForeignKey(
        Table,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )
    payment_status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="unpaid",
    )
    payment_method = models.CharField(
        max_length=10,
        choices=PAYMENT_METHOD_CHOICES,
        blank=True,
        default="",
    )
    payment_verified_at = models.DateTimeField(
        blank=True,
        null=True,
    )
    order_time = models.DateTimeField(auto_now_add=True)

    def mark_paid(self):
        self.payment_status = "paid"
        self.payment_verified_at = timezone.now()
        self.save(
            update_fields=["payment_status", "payment_verified_at"]
        )

    def __str__(self):
        return f"Order #{self.id} - Table {self.table.table_number}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
    )
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    customization = models.JSONField(default=dict, blank=True)
    customization_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    @property
    def subtotal(self):
        return self.quantity * (
            self.price + self.customization_price
        )

    def __str__(self):
        return f"{self.menu_item.name} x {self.quantity}"

from decimal import Decimal

from django.db import models
from django.utils import timezone


class Table(models.Model):
    table_number = models.PositiveIntegerField(unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"Table {self.table_number}"


class Category(models.Model):
    LAYOUT_CHOICES = [
        ("auto", "Automatic"),
        ("list", "List card"),
        ("grid", "Grid card"),
        ("big", "Big card"),
    ]

    name = models.CharField(max_length=100)
    image = models.ImageField(upload_to="categories/", blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    layout = models.CharField(
        max_length=10,
        choices=LAYOUT_CHOICES,
        default="auto",
    )

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="menu_items",
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    image = models.ImageField(upload_to="menu/", blank=True, null=True)
    is_available = models.BooleanField(default=True)
    is_veg = models.BooleanField(default=True)
    is_bestseller = models.BooleanField(default=False)

    def __str__(self):
        return self.name

from django.core.validators import MinValueValidator


class CustomizationGroup(models.Model):
    CHOICE_TYPES = [
        ("single", "Choose one"),
        ("multiple", "Choose many"),
    ]

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="customization_groups",
    )
    name = models.CharField(max_length=100)
    choice_type = models.CharField(
        max_length=10,
        choices=CHOICE_TYPES,
        default="multiple",
    )
    is_required = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.menu_item.name} - {self.name}"


class CustomizationOption(models.Model):
    group = models.ForeignKey(
        CustomizationGroup,
        on_delete=models.CASCADE,
        related_name="options",
    )
    name = models.CharField(max_length=100)
    extra_price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    is_default = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.name} (+₹{self.extra_price})"


class Banner(models.Model):
    title = models.CharField(max_length=80)
    subtitle = models.CharField(max_length=120, blank=True)
    tag = models.CharField(max_length=30, blank=True)
    image = models.ImageField(upload_to="banners/", blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.title


class Order(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("preparing", "Preparing"),
        ("ready", "Ready"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("unpaid", "Unpaid"),
        ("paid", "Paid"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("cash", "Cash"),
        ("upi", "UPI"),
    ]

    table = models.ForeignKey(
        Table,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
    )
    payment_status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="unpaid",
    )
    payment_method = models.CharField(
        max_length=10,
        choices=PAYMENT_METHOD_CHOICES,
        blank=True,
        default="",
    )
    payment_verified_at = models.DateTimeField(
        blank=True,
        null=True,
    )
    order_time = models.DateTimeField(auto_now_add=True)

    def mark_paid(self):
        self.payment_status = "paid"
        self.payment_verified_at = timezone.now()
        self.save(
            update_fields=["payment_status", "payment_verified_at"]
        )

    def __str__(self):
        return f"Order #{self.id} - Table {self.table.table_number}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
    )
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    customization = models.JSONField(default=dict, blank=True)
    customization_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    @property
    def subtotal(self):
        return self.quantity * (
            self.price + self.customization_price
        )

    def __str__(self):
        return f"{self.menu_item.name} x {self.quantity}"


class Expense(models.Model):
    CATEGORY_CHOICES = [
        ("ingredients", "Ingredients"),
        ("salary", "Salary"),
        ("rent", "Rent"),
        ("electricity", "Electricity"),
        ("gas", "Gas"),
        ("maintenance", "Maintenance"),
        ("other", "Other"),
    ]

    title = models.CharField(max_length=120)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    date = models.DateField(default=timezone.localdate)
    payment_method = models.CharField(
        max_length=10,
        choices=Order.PAYMENT_METHOD_CHOICES,
        default="cash",
    )
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.title} - ₹{self.amount}"

class SnookerSession(models.Model):
    table = models.CharField(max_length=3)
    price = models.PositiveIntegerField()
    minutes = models.PositiveIntegerField()
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    amount = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["table"],
                condition=models.Q(ended_at__isnull=True),
                name="one_running_timer_per_table",
            )
        ]
        