from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tickets', '0006_alter_ticket_category'),
    ]

    operations = [
        migrations.AlterField(
            model_name='ticket',
            name='category',
            field=models.CharField(
                choices=[
                    ('network', 'Mạng LAN / Wi-Fi'),
                    ('vpn', 'Kết nối VPN'),
                    ('printer', 'Máy in'),
                    ('tv_projector', 'TV / Máy chiếu'),
                    ('other', 'Sự cố khác'),
                ],
                default='other',
                max_length=50,
            ),
        ),
    ]
