from django.urls import include
from django.urls import re_path
from rest_framework import routers

from .viewsets.course_session import CourseSessionViewset
from .viewsets.lesson_plan_session import LessonPlanSessionViewset

router = routers.SimpleRouter()
router.register(r"coursesession", CourseSessionViewset, basename="coursesession")
router.register(
    r"lessonplansession", LessonPlanSessionViewset, basename="lessonplansession"
)

urlpatterns = [re_path(r"^", include(router.urls))]
