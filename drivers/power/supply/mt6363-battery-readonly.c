// SPDX-License-Identifier: GPL-2.0-only
/*
 * Read-only battery observer for the MT6363 AUXADC on rodin.
 *
 * Exposes voltage from the BATADC IIO channel and, only when the board
 * provides a measured NTC ratio table in DT, temperature derived from
 * BAT_TEMP/VTREF.  This driver never writes to I2C or SPMI, never
 * touches the bq28z610 gauge, and never fabricates capacity, status or
 * temperature: without an NTC table the TEMP property is absent, and
 * any IIO error is propagated to userspace instead of a fallback value.
 */
#include <linux/err.h>
#include <linux/iio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/sort.h>

struct mt6363_batt_ntc_point {
	s32 temp_deci_c;
	u32 ratio_permille;
};

struct mt6363_batt {
	struct device *dev;
	struct iio_channel *batadc;
	struct iio_channel *bat_temp;
	struct iio_channel *vtref;
	struct mt6363_batt_ntc_point *ntc;
	unsigned int ntc_points;
	struct power_supply_desc desc;
	struct power_supply *psy;
};

static int mt6363_batt_read_mv(struct iio_channel *chan, int *mv)
{
	int ret;

	ret = iio_read_channel_processed(chan, mv);
	if (ret < 0)
		return ret;
	if (*mv < 0)
		return -ERANGE;
	return 0;
}

static int mt6363_batt_temp_deci_c(struct mt6363_batt *batt, int *temp)
{
	int bat_temp_mv, vtref_mv, ret;
	u32 ratio;
	unsigned int i;

	if (!batt->ntc_points)
		return -ENODATA;

	ret = mt6363_batt_read_mv(batt->bat_temp, &bat_temp_mv);
	if (ret)
		return ret;
	ret = mt6363_batt_read_mv(batt->vtref, &vtref_mv);
	if (ret)
		return ret;
	if (!vtref_mv)
		return -ERANGE;

	ratio = div_u64((u64)bat_temp_mv * 1000, vtref_mv);

	/* Table is sorted by ascending ratio; clamp, never extrapolate. */
	if (ratio <= batt->ntc[0].ratio_permille) {
		*temp = batt->ntc[0].temp_deci_c;
		return 0;
	}
	for (i = 1; i < batt->ntc_points; i++) {
		s64 num, den;

		if (ratio > batt->ntc[i].ratio_permille)
			continue;
		den = batt->ntc[i].ratio_permille -
		      batt->ntc[i - 1].ratio_permille;
		if (!den)
			return -EINVAL;
		num = (s64)(batt->ntc[i].temp_deci_c -
			    batt->ntc[i - 1].temp_deci_c) *
		      (ratio - batt->ntc[i - 1].ratio_permille);
		*temp = batt->ntc[i - 1].temp_deci_c + div_s64(num, den);
		return 0;
	}
	*temp = batt->ntc[batt->ntc_points - 1].temp_deci_c;
	return 0;
}

static int mt6363_batt_get_property(struct power_supply *psy,
				    enum power_supply_property psp,
				    union power_supply_propval *val)
{
	struct mt6363_batt *batt = power_supply_get_drvdata(psy);
	int mv, ret;

	switch (psp) {
	case POWER_SUPPLY_PROP_PRESENT:
		val->intval = 1;
		return 0;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		ret = mt6363_batt_read_mv(batt->batadc, &mv);
		if (ret)
			return ret;
		val->intval = mv * 1000; /* mV -> uV */
		return 0;
	case POWER_SUPPLY_PROP_TEMP:
		return mt6363_batt_temp_deci_c(batt, &val->intval);
	default:
		return -EINVAL;
	}
}

static enum power_supply_property mt6363_batt_props[] = {
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_TEMP,
};

static const struct power_supply_desc mt6363_batt_desc = {
	.name = "battery",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = mt6363_batt_props,
	.num_properties = ARRAY_SIZE(mt6363_batt_props),
	.get_property = mt6363_batt_get_property,
	.no_thermal = true,
};

static int mt6363_batt_ntc_cmp(const void *a, const void *b)
{
	const struct mt6363_batt_ntc_point *pa = a;
	const struct mt6363_batt_ntc_point *pb = b;

	if (pa->ratio_permille < pb->ratio_permille)
		return -1;
	if (pa->ratio_permille > pb->ratio_permille)
		return 1;
	return 0;
}

static int mt6363_batt_parse_ntc(struct mt6363_batt *batt)
{
	struct device *dev = batt->dev;
	int count, i, ret;
	u32 *raw;

	count = device_property_count_u32(dev, "mediatek,ntc-ratio-table");
	if (count == -EINVAL)
		return 0; /* No measured curve: TEMP stays absent. */
	if (count < 4 || count % 2)
		return dev_err_probe(dev, -EINVAL,
				     "ntc-ratio-table needs >=2 pairs\n");

	raw = devm_kmalloc_array(dev, count, sizeof(*raw), GFP_KERNEL);
	if (!raw)
		return -ENOMEM;
	ret = device_property_read_u32_array(dev, "mediatek,ntc-ratio-table",
					     raw, count);
	if (ret)
		return ret;

	batt->ntc_points = count / 2;
	batt->ntc = devm_kmalloc_array(dev, batt->ntc_points,
				       sizeof(*batt->ntc), GFP_KERNEL);
	if (!batt->ntc)
		return -ENOMEM;
	for (i = 0; i < batt->ntc_points; i++) {
		batt->ntc[i].temp_deci_c = (s32)raw[i * 2];
		batt->ntc[i].ratio_permille = raw[i * 2 + 1];
		if (!batt->ntc[i].ratio_permille ||
		    batt->ntc[i].ratio_permille > 1000)
			return dev_err_probe(dev, -EINVAL,
					     "ntc ratio out of range\n");
	}
	sort(batt->ntc, batt->ntc_points, sizeof(*batt->ntc),
	     mt6363_batt_ntc_cmp, NULL);
	return 0;
}

static int mt6363_batt_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct power_supply_config cfg = { };
	struct mt6363_batt *batt;
	int ret;

	batt = devm_kzalloc(dev, sizeof(*batt), GFP_KERNEL);
	if (!batt)
		return -ENOMEM;
	batt->dev = dev;

	batt->batadc = devm_iio_channel_get(dev, "batadc");
	if (IS_ERR(batt->batadc))
		return dev_err_probe(dev, PTR_ERR(batt->batadc),
				     "batadc channel\n");
	batt->bat_temp = devm_iio_channel_get(dev, "bat-temp");
	if (IS_ERR(batt->bat_temp))
		return dev_err_probe(dev, PTR_ERR(batt->bat_temp),
				     "bat-temp channel\n");
	batt->vtref = devm_iio_channel_get(dev, "vtref");
	if (IS_ERR(batt->vtref))
		return dev_err_probe(dev, PTR_ERR(batt->vtref),
				     "vtref channel\n");

	ret = mt6363_batt_parse_ntc(batt);
	if (ret)
		return ret;

	/* TEMP is only advertised with a measured board NTC curve. */
	batt->desc = mt6363_batt_desc;
	if (!batt->ntc_points)
		batt->desc.num_properties--;

	cfg.drv_data = batt;
	batt->psy = devm_power_supply_register(dev, &batt->desc, &cfg);
	if (IS_ERR(batt->psy))
		return dev_err_probe(dev, PTR_ERR(batt->psy),
				     "register power_supply\n");
	return 0;
}

static const struct of_device_id mt6363_batt_of_match[] = {
	{ .compatible = "mediatek,mt6363-battery-readonly" },
	{ }
};
MODULE_DEVICE_TABLE(of, mt6363_batt_of_match);

static struct platform_driver mt6363_batt_driver = {
	.driver = {
		.name = "mt6363-battery-readonly",
		.of_match_table = mt6363_batt_of_match,
	},
	.probe = mt6363_batt_probe,
};
module_platform_driver(mt6363_batt_driver);

MODULE_DESCRIPTION("MT6363 AUXADC read-only battery observer");
MODULE_LICENSE("GPL");
