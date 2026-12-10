from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('recommender', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='prediction',
            name='soil_type',
            field=models.CharField(default='loamy', max_length=20),
        ),
    ]
