import json
import math

from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import SnookerSession

TABLES = ("S1", "S2")


def _seconds(session, end):
    return max(0, int((end - session.started_at).total_seconds()))


def _state():
    now = timezone.now()
    tables = {}
    for table in TABLES:
        s = SnookerSession.objects.filter(table=table).order_by("-id").first()
        if s:
            tables[table] = {
                "running": s.ended_at is None,
                "price": s.price,
                "minutes": s.minutes,
                "elapsed": _seconds(s, now),
            }
    return tables


@staff_member_required
@require_http_methods(["GET", "POST"])
def admin_snooker(request):
    if request.method == "GET":
        return JsonResponse({"tables": _state()})

    try:
        body = json.loads(request.body)
        table, action = body["table"], body["action"]
        if table not in TABLES or action not in ("start", "stop"):
            raise ValueError
        if action == "start":
            price, minutes = int(body["price"]), int(body["minutes"])
            if price <= 0 or minutes <= 0:
                raise ValueError
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Invalid request"}, status=400)

    session = SnookerSession.objects.filter(
        table=table, ended_at__isnull=True).first()
    bill = None

    if action == "start":
        if session:
            return JsonResponse({"error": "Timer is already running"}, status=409)
        SnookerSession.objects.create(table=table, price=price, minutes=minutes)
    else:
        if not session:
            return JsonResponse({"error": "No timer is running"}, status=409)
        session.ended_at = timezone.now()
        seconds = _seconds(session, session.ended_at)
        session.amount = math.ceil(seconds * session.price / (session.minutes * 60))
        session.save(update_fields=["ended_at", "amount"])
        bill = {"seconds": seconds, "amount": session.amount}

    return JsonResponse({"tables": _state(), "bill": bill})