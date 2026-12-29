# Use Docker's official Python mirror to avoid Docker Hub pull-rate limits.
FROM public.ecr.aws/docker/library/python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY test_discounts.py email_codes.py test_email_codes.py order_inputs.py test_order_inputs.py subscriptions.py test_subscriptions.py product_details.py product_order.py product_announcements.py pandora_admin.py test_payment_execution.py test_sync_client.py payment_execution.py payment_diagnostics.py pandora_catalog_sync.py pandora_stock_notifications.py telegram_payments.py customer_inbox.py required_group.py channel_catalog.py bot.py pandora_home.py catalog.json storefront.py product_options.py discounts.py payment_methods.py imported_catalog.json iptv_extension.py broadcast_admin.py chatgpt_extension.py welcome_editor.py local_delivery.py private_messages.py loyalty.py runner.py sync_client.py group_notifications.py test_group_notifications.py ./
COPY scripts/ ./scripts/
COPY merchant_catalog.py telegram_product_admin.py telegram_stock_admin.py test_runner.py notification_bot.py test_notification_bot.py payment_mode.py test_payment_mode.py ./
COPY assets/ ./assets/
COPY otp_bridge.py category_codes.py test_category_codes.py catalog_language.py button_icons.py button_layout.py test_admin_icons.py test_button_names.py ./
COPY owner_stock.py animated_button_icons.py owner_buttons.py owner_dashboard.py wallet_deposits.py test_wallet_deposits.py button_layout.py test_animated_button_icons.py ./
COPY otp_service/ ./otp_service/
RUN python -m unittest -v test_discounts test_payment_execution test_sync_client test_subscriptions test_order_inputs test_email_codes test_category_codes test_notification_bot test_runner otp_service.test_server test_admin_icons test_animated_button_icons test_group_notifications test_wallet_deposits
CMD ["python", "runner.py"]
