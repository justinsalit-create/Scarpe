#!/bin/bash
# Runs every lane loop at once and waits. Started as a tracked background job so the container stays up;
# when that job is stopped at its time limit, it is started again straight away.
cd /home/user/Scarpe
tools/lanes/columbus_loop.sh & tools/lanes/uk_loop.sh & tools/lanes/uk_cc_loop.sh & tools/lanes/uk_dir_loop.sh & tools/lanes/uk_wdc_loop.sh & tools/lanes/uk_fhrs_loop.sh & tools/lanes/uk_ch_loop.sh &
wait
