from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field


class TimeRangeSerializer(serializers.Serializer):
    start = serializers.TimeField(format="%H:%M")
    end = serializers.TimeField(format="%H:%M")

    def validate(self, data):
        if data["start"] >= data["end"]:
            raise serializers.ValidationError("end must be greater than start")
        return data


class DayConfigSerializer(serializers.Serializer):
    active = serializers.BooleanField()
    windows = serializers.ListField(child=TimeRangeSerializer(), allow_empty=True)


class AvailabilityTemplateSerializer(serializers.Serializer):
    timeZone = serializers.CharField(required=False)
    maxAdvanceDays = serializers.IntegerField(min_value=1, max_value=180)
    defaultLessonDuration = serializers.ChoiceField(choices=[30, 45, 60, 90, 120])
    breakBetweenMinutes = serializers.ChoiceField(choices=[0, 5, 10, 15, 20, 30])
    days = serializers.DictField(child=DayConfigSerializer())
    version = serializers.IntegerField(required=False)
    updatedAt = serializers.DateTimeField(required=False)

    def validate_days(self, val):
        for k in val.keys():
            try:
                wd = int(k)
            except ValueError:
                raise serializers.ValidationError("Weekday keys must be integers 0..6")
            if wd < 0 or wd > 6:
                raise serializers.ValidationError("Weekday out of range")
        return val

    def validate(self, data):
        # enforce allowed sets and overlap rules
        allowed_durations = {30, 45, 60, 90, 120}
        if data["defaultLessonDuration"] not in allowed_durations:
            raise serializers.ValidationError({"defaultLessonDuration": "unsupported duration"})
        allowed_breaks = {0, 5, 10, 15, 20, 30}
        if data["breakBetweenMinutes"] not in allowed_breaks:
            raise serializers.ValidationError({"breakBetweenMinutes": "unsupported break"})
        # 5-min granularity and no overlap within each day
        for wd, cfg in data["days"].items():
            intervals = []
            for tr in cfg["windows"]:
                st = tr["start"]
                en = tr["end"]
                if st.minute % 5 != 0 or en.minute % 5 != 0:
                    raise serializers.ValidationError({"days": f"{wd}: minutes must align to 5"})
                intervals.append((st, en))
            intervals.sort(key=lambda x: x[0])
            for i in range(1, len(intervals)):
                prev = intervals[i-1]
                cur = intervals[i]
                if cur[0] < prev[1]:
                    raise serializers.ValidationError({"days": f"{wd}: windows overlap"})
        return data


class ExceptionUpsertSerializer(serializers.Serializer):
    """
    Create exception for a date (open or close specific windows)
    """
    date = serializers.DateField()
    isOpen = serializers.BooleanField()
    windows = serializers.ListField(
        child=serializers.DictField(child=serializers.TimeField(format="%H:%M")),
        required=False
    )

    def validate(self, data):
        if data["isOpen"]:
            if not data.get("windows"):
                raise serializers.ValidationError("Open exception requires windows")
        return data


class AvailabilityQuerySerializer(serializers.Serializer):
    dateFrom = serializers.DateField()
    dateTo = serializers.DateField()
    slotMinutes = serializers.IntegerField(required=False, min_value=15, max_value=120)


class ExceptionsListQuerySerializer(serializers.Serializer):
    dateFrom = serializers.DateField()
    dateTo = serializers.DateField()


class QuickSettingsSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    autoApproveRegulars = serializers.BooleanField()
    minAdvanceHours = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    bufferBetweenLessons = serializers.IntegerField(required=False, allow_null=True, min_value=0)


class TutorStatsOut(serializers.Serializer):
    bookingRate = serializers.FloatField()
    utilization = serializers.FloatField()
    pendingCount = serializers.IntegerField()
    monthlyProjection = serializers.IntegerField()


class SchedulePerformanceOut(serializers.Serializer):
    peakHours = serializers.ListField(child=serializers.ListField(child=serializers.CharField()))
    avgAdvanceDays = serializers.FloatField()
    utilizationPct = serializers.FloatField()
    popularTimes = serializers.ListField(child=serializers.CharField())


class TimeOffCreateSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["vacation", "break"])  # semantic label
    title = serializers.CharField(required=False, allow_blank=True, max_length=140)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    startDate = serializers.DateField()
    endDate = serializers.DateField()

    def validate(self, data):
        if data["startDate"] > data["endDate"]:
            raise serializers.ValidationError({"date": "startDate must be <= endDate"})
        return data


class TimeOffItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    type = serializers.CharField()
    title = serializers.CharField(allow_blank=True)
    reason = serializers.CharField(allow_blank=True)
    startDate = serializers.DateField()
    endDate = serializers.DateField()
    createdAt = serializers.DateTimeField()
    updatedAt = serializers.DateTimeField()


class TimeOffUpdateSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["vacation", "break"], required=False)
    title = serializers.CharField(required=False, allow_blank=True, max_length=140)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    startDate = serializers.DateField(required=False)
    endDate = serializers.DateField(required=False)

    def validate(self, data):
        if ("startDate" in data and "endDate" in data) and data["startDate"] > data["endDate"]:
            raise serializers.ValidationError({"date": "startDate must be <= endDate"})
        return data


class TimeOffQuerySerializer(serializers.Serializer):
    dateFrom = serializers.DateField(required=False)
    dateTo = serializers.DateField(required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=50)
    cursor = serializers.CharField(required=False)

    def validate(self, data):
        # If both provided, ensure valid range
        if data.get("dateFrom") and data.get("dateTo"):
            if data["dateFrom"] > data["dateTo"]:
                raise serializers.ValidationError({"date": "dateFrom must be <= dateTo"})
        return data


class SlotItemSerializer(serializers.Serializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    status = serializers.ChoiceField(choices=["available", "booked", "break"], required=False)


class SlotsOutSerializer(serializers.Serializer):
    timeZone = serializers.CharField()
    generatedAt = serializers.DateTimeField()
    slotMinutes = serializers.IntegerField()
    slots = serializers.ListField(child=SlotItemSerializer())
