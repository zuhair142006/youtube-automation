from django.contrib import admin

from .models import Product, ProductImage, ScheduledPost, Video, YouTubeAccount

admin.site.register(Product)
admin.site.register(ProductImage)
admin.site.register(Video)
admin.site.register(YouTubeAccount)


@admin.register(ScheduledPost)
class ScheduledPostAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "status", "publish_at", "attempts")
    list_filter = ("status",)
