from django.shortcuts import render, redirect, get_object_or_404
from .models import *
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.db.models import Count
from django.core.paginator import Paginator
from datetime import timedelta
import json
import math

from .ml.loader import predict_one, load_bundle
from django.db import connection


# ================= COMMON =================
def is_staff(user):
    return user.is_authenticated and user.is_staff


# ================= HOME =================
def home(request):
    total_users = User.objects.filter(is_staff=False).count()
    total_predictions = Prediction.objects.count()

    return render(request, "home.html", {"total_users": total_users, "total_predictions": total_predictions, "team_members": TEAM_MEMBERS})


# ================= SIGNUP =================
def signup_view(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        phone = request.POST.get("phone", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")
        agree = request.POST.get("agree")

        if not all([name, phone, email, password, confirm_password]):
            messages.error(request, "Please fill all required fields.")
            return redirect("signup")

        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return redirect("signup")

        if len(password) < 6:
            messages.error(request, "Password should be at least 6 characters.")
            return redirect("signup")

        if not agree:
            messages.error(request, "You must agree to the terms and privacy policy.")
            return redirect("signup")

        if User.objects.filter(username=email).exists():
            messages.error(request, "Account already exists with this email.")
            return redirect("signup")

        first, last = (name.split(" ", 1) + [""])[:2]
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=first,
            last_name=last,
        )
        UserProfile.objects.create(user=user, phone=phone)
        login(request, user)

        messages.success(request, "Account created successfully!")
        return redirect("predict")

    return render(request, "signup.html")


# ================= LOGIN =================
def login_view(request):
    if request.method == "POST":
        identifier = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        account = (
            User.objects.filter(email__iexact=identifier).first()
            or User.objects.filter(username__iexact=identifier).first()
        )

        user = authenticate(
            request,
            username=account.username if account else identifier,
            password=password,
        )

        if not user:
            messages.error(request, "Invalid Login Credentials")
            return redirect("login")

        if user.is_staff:
            messages.error(request, "Admin accounts must use the admin login page.")
            return redirect("login")

        login(request, user)
        messages.success(request, "Login successful!")
        return redirect("predict")

    return render(request, "login.html")


# ================= LOGOUT =================
def logout_view(request):
    logout(request)
    messages.success(request, "Logout successfully!")
    return redirect("login")


# ================= PREDICT =================
def build_prediction_guidance(data, soil_type):
    guidance = {}

    soil_advice = {
        "sandy": "Improve water retention with compost or well-rotted manure and irrigate in shorter, more frequent intervals.",
        "loamy": "This is generally fertile and well-drained. Maintain organic matter and avoid over-irrigation.",
        "clayey": "Improve drainage with organic matter and avoid working the soil when it is wet.",
        "silty": "Maintain soil structure with mulch and avoid compaction; irrigate evenly.",
        "peaty": "Improve drainage if needed and test pH regularly before liming or fertilizing.",
        "chalky": "Test micronutrients regularly and add suitable organic amendments to improve nutrient availability.",
    }
    guidance["soil"] = soil_advice.get(soil_type, "Test and maintain suitable soil conditions before sowing.")

    if data["ph"] < 5.5:
        guidance["ph"] = "Soil pH is acidic. Test the soil and consider lime treatment before planting, based on an agricultural expert's recommendation."
    elif data["ph"] > 7.5:
        guidance["ph"] = "Soil pH is alkaline. Test soil nutrients and use suitable amendments or crop-specific practices."
    else:
        guidance["ph"] = "Soil pH is within a suitable range for many crops. Retest after major amendments."

    low_nutrients = [name for name in ("N", "P", "K") if data[name] < 20]
    if low_nutrients:
        guidance["nutrients"] = "The {} value(s) may be low. Confirm with a soil test before applying fertilizer.".format(", ".join(low_nutrients))
    else:
        guidance["nutrients"] = "N-P-K levels appear adequate. Apply fertilizer in balanced quantities and avoid excess use."

    if data["rainfall"] < 50:
        guidance["water"] = "Low rainfall is recorded. Use an irrigation schedule and mulch to reduce water loss."
    elif data["humidity"] > 85:
        guidance["water"] = "High humidity may increase disease risk. Use good drainage, air circulation, and disease monitoring."
    else:
        guidance["water"] = "Use water according to the crop stage; avoid both water stress and waterlogging."

    guidance["monitor"] = "Before sowing, confirm the recommendation with a local agricultural officer and consider local climate, seed quality, and market demand."
    return guidance


@login_required
def predict_view(request):
    feature_order = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]
    result = None
    last_data = None
    prediction_guidance = None

    if request.method == "POST":
        data = {}

        try:
            for c in feature_order:
                value = request.POST.get(c)
                if not value:
                    messages.error(request, f"{c} is required")
                    return redirect("predict")

                number = float(value)
                if not math.isfinite(number):
                    raise ValueError
                data[c] = number

        except ValueError:
            messages.error(request, "Please enter valid numeric values.")
            return redirect("predict")

        if data["humidity"] < 0 or data["humidity"] > 100:
            messages.error(request, "Humidity must be between 0 and 100.")
            return redirect("predict")

        if data["ph"] < 0 or data["ph"] > 14:
            messages.error(request, "Soil pH must be between 0 and 14.")
            return redirect("predict")

        for field in ("N", "P", "K", "temperature", "rainfall"):
            if data[field] < 0:
                messages.error(request, f"{field} cannot be negative.")
                return redirect("predict")

        soil_type = request.POST.get("soil_type", "").strip().lower()
        allowed_soil_types = {"sandy", "loamy", "clayey", "silty", "peaty", "chalky"}
        if soil_type not in allowed_soil_types:
            messages.error(request, "Please select a valid soil type.")
            return redirect("predict")

        label = predict_one(data)
        try:
            Prediction.objects.create(
                user=request.user,
                **data,
                soil_type=soil_type,
                predicted_label=label
            )
        except Exception:
            if connection.vendor == "sqlite":
                with connection.cursor() as cursor:
                    cursor.execute("PRAGMA table_info(recommender_prediction)")
                    columns = {row[1] for row in cursor.fetchall()}
                    if "soil_type" not in columns:
                        cursor.execute(
                            "ALTER TABLE recommender_prediction "
                            "ADD COLUMN soil_type varchar(20) NOT NULL DEFAULT 'loamy'"
                        )
                Prediction.objects.create(
                    user=request.user,
                    **data,
                    soil_type=soil_type,
                    predicted_label=label
                )
            else:
                raise

        result = label
        last_data = {**data, "soil_type": soil_type}
        prediction_guidance = build_prediction_guidance(data, soil_type)
        messages.success(request, f"Recommended Crop: {label}")

    return render(request, "predict.html", locals())


# ================= USER HISTORY =================
@login_required
def user_history_view(request):
    predictions = Prediction.objects.filter(user=request.user).order_by('-created_at')
    return render(request, "history.html", {"predictions": predictions})


# ================= DELETE HISTORY =================
@login_required
def user_delete_prediction(request, id):
    prediction = get_object_or_404(Prediction, id=id, user=request.user)
    prediction.delete()
    messages.success(request, "Entry Removed from history")
    return redirect("user_history")


# ================= PROFILE =================
@login_required
def profile_view(request):
    profile, created = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        name = request.POST.get("name")
        phone = request.POST.get("phone")

        if name:
            parts = name.split(" ", 1)
            request.user.first_name = parts[0]
            request.user.last_name = parts[1] if len(parts) > 1 else ""

        if phone:
            profile.phone = phone

        request.user.save()
        profile.save()
        messages.success(request, "Profile Updated successfully!")

    full_name = request.user.get_full_name()
    return render(request, "profile.html", locals())


# ================= CHANGE PASSWORD =================
@login_required
def change_password_view(request):
    if request.method == "POST":
        current = request.POST.get("current_password")
        new = request.POST.get("new_password")
        confirm = request.POST.get("confirm_password")

        if not request.user.check_password(current):
            messages.error(request, "Current Password is incorrect")
            return redirect("change_password")

        if len(new) < 6:
            messages.error(request, "New Password must be at least 6 characters.")
            return redirect("change_password")

        if new != confirm:
            messages.error(request, "New Passwords do not match.")
            return redirect("change_password")

        request.user.set_password(new)
        request.user.save()

        user = authenticate(request, username=request.user.username, password=new)
        if user:
            login(request, user)

        messages.success(request, "Password changed successfully!")
        return redirect("change_password")

    return render(request, "change_password.html")


# ================= ADMIN LOGIN =================
def admin_login_view(request):
    if request.method == "POST":
        username = request.POST.get("username") or request.POST.get("email") or ""
        password = request.POST.get("password")

        user = authenticate(request, username=username.strip(), password=password)

        if not user:
            messages.error(request, "Invalid Login Credentials")
            return redirect("admin_login")

        if not user.is_staff:
            messages.error(request, "You are not authorized for admin panel")
            return redirect("admin_login")

        if not user.email:
            messages.error(request, "Admin account has no email address configured.")
            return redirect("admin_login")

        login(request, user)
        messages.success(request, "Admin login successful!")
        return redirect("admin_dashboard")

    return render(request, "admin_login.html")


# ================= ADMIN DASHBOARD =================
@user_passes_test(is_staff, login_url='admin_login')
def admin_dashboard_view(request):
    total_users = User.objects.filter(is_staff=False).count()
    total_predictions = Prediction.objects.count()

    crop_qs = (
        Prediction.objects.values('predicted_label')
        .annotate(c=Count('id'))
        .order_by('-c')[:10]
    )

    crop_labels = [i['predicted_label'].title() for i in crop_qs]
    crop_counts = [i['c'] for i in crop_qs]

    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]

    day_labels = [d.strftime("%d %b") for d in days]
    day_counts = [Prediction.objects.filter(created_at__date=d).count() for d in days]

    context = {
        "total_users": total_users,
        "total_predictions": total_predictions,
        "crop_labels": json.dumps(crop_labels),
        "crop_counts": json.dumps(crop_counts),
        "day_labels": json.dumps(day_labels),
        "day_counts": json.dumps(day_counts),
    }

    return render(request, "admin_dashboard.html", context)


# ================= ADMIN USERS =================
@user_passes_test(is_staff, login_url='admin_login')
def admin_users_view(request):
    users = User.objects.filter(is_staff=False)
    return render(request, "admin_views_users.html", {"users": users})


# ================= ADMIN USERS DELETE =================
@user_passes_test(is_staff, login_url='admin_login')
def admin_users_delete(request, id):
    user = get_object_or_404(User, id=id, is_staff=False)
    user.delete()
    messages.success(request, "User Deleted Successfully")
    return redirect("admin_users_view")


# ================= ADMIN PREDICTIONS =================
@user_passes_test(is_staff, login_url='admin_login')
def admin_predictions_view(request):
    qs = Prediction.objects.select_related('user').order_by('-created_at')

    crop = request.GET.get('crop')
    start = request.GET.get('start')
    end = request.GET.get('end')

    if crop:
        qs = qs.filter(predicted_label__iexact=crop)

    d_start = parse_date(start) if start else None
    d_end = parse_date(end) if end else None

    if d_start:
        qs = qs.filter(created_at__date__gte=d_start)

    if d_end:
        qs = qs.filter(created_at__date__lte=d_end)

    paginator = Paginator(qs, 10)
    page_number = request.GET.get('page')
    qs = paginator.get_page(page_number)

    crops = Prediction.objects.values_list('predicted_label', flat=True).distinct()

    context = {
        "qs": qs,
        "crops": crops,
        "current_crop": crop,
        "start": start,
        "end": end,
    }
    return render(request, "admin_view_predictions.html", context)


# ================= ADMIN DELETE PREDICTION =================
@user_passes_test(is_staff, login_url='admin_login')
def admin_delete_prediction(request, id):
    prediction = get_object_or_404(Prediction, id=id)
    prediction.delete()
    messages.success(request, "Prediction deleted successfully")
    return redirect('admin_view_predictions')

#============= ADMIN CHANGE PASSWORD==========
@login_required
def admin_change_password_view(request):
    if request.method == "POST":
        current = request.POST.get("current_password")
        new = request.POST.get("new_password")
        confirm = request.POST.get("confirm_password")

        if not request.user.check_password(current):
            messages.error(request, "Current Password is incorrect")
            return redirect("change_password")

        if len(new) < 6:
            messages.error(request, "New Password must be at least 6 characters.")
            return redirect("change_password")

        if new != confirm:
            messages.error(request, "New Passwords do not match.")
            return redirect("change_password")

        request.user.set_password(new)
        request.user.save()

        user = authenticate(request, username=request.user.username, password=new)
        if user:
            login(request, user)

        messages.success(request, "Password changed successfully!")
        return redirect("admin_change_password")

    return render(request, "admin_change_password.html")


# ================= TEAM =================
TEAM_MEMBERS = [
    {"name": "Ravikant Diwakar", "course": "B.Tech | CSE", "college": "KIIT UNIVERSITY", "image": "images/1.jpeg"},
    {"name": "Gaurav Kumar", "course": "B.Tech | CSE", "college": "KIIT UNIVERSITY", "image": "images/2.jpeg"},
    {"name": "Amit Kumar", "course": "B.Tech | CSE", "college": "KIIT UNIVERSITY", "image": "images/3.jpeg"},
    {"name": "Aditya Chaudhary", "course": "B.Tech | CSE", "college": "KIIT UNIVERSITY", "image": "images/4.jpeg"},
    {"name": "Abhijit Kumar", "course": "B.Tech | CSE", "college": "KIIT UNIVERSITY", "image": "images/5.jpeg"},
]


def team_members_view(request):
    return render(request, "team_members.html", {"team_members": TEAM_MEMBERS})


# ================= DEVELOPMENT =================
def development_view(request):
    return render(request, "development.html")


# ================= ABOUT =================
def about_view(request):
    return render(request, "about.html")



