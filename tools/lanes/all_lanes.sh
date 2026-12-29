#!/bin/bash
# Runs every lane loop at once and waits. Started as a tracked background job so the container stays up;
# when that job is stopped at its time limit, it is started again straight away. A loop that is already
# running (started by an earlier job) is not started twice.
cd /home/user/Scarpe
for l in columbus_loop uk_loop uk_cc_loop uk_dir_loop uk_wdc_loop uk_fhrs_loop uk_ch_loop uk_ch2_loop uk_ch6_loop uk_ch9_loop uk_ch10_loop uk_ch11_loop uk_ch12_loop uk_chnew_loop uk_fhrs2_loop uk_salsa_loop uk_off_loop uk_ae_loop uk_ov2_loop uk_ov3_loop uk_ov4_loop gtm_export_loop gtm_hooks_loop gtm_wikidata_loop gtm_off_loop gtm_overture_loop gtm_overture3_loop gtm_awards_loop gtm_wdc_loop gtm_wdc_domains_loop gtm_wdc_com_loop uk_wdc_sites_loop gtm_ttb_loop gtm_wdc_gen_loop uk_ipo_loop gtm_obdb_loop; do
  pgrep -f "tools/lanes/$l.sh" > /dev/null || tools/lanes/$l.sh &
done
while pgrep -f "tools/lanes/(columbus|uk)_" > /dev/null; do sleep 60; done
