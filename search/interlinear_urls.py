from django.urls import path

from .views.interlinear_views import interlinear_book, interlinear_chapter, interlinear_index

urlpatterns = [
    path('', interlinear_index, name='interlinear_index'),
    path('<slug:slug>/', interlinear_book, name='interlinear_book'),
    path('<slug:slug>/<int:number>/', interlinear_chapter, name='interlinear_chapter'),
]
