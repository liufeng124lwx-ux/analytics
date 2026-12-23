#!/bin/bash
# Run on the server as root, in a terminal. Asks for the Feishu bot's webhook and secret (not
# shown while typing), sends a test message, and turns the schedule on only if it arrives.
set -eu
umask 077
cd /opt/analytics
read -rsp "Webhook 地址（粘贴后回车，不会显示）: " webhook; echo
read -rsp "签名密钥（粘贴后回车，不会显示）: " secret; echo
webhook=${webhook//[[:space:]]/}; secret=${secret//[[:space:]]/}
case $webhook in
  https://open.feishu.cn/open-apis/bot/v2/hook/?*) ;;
  *) echo "Webhook 地址不对，应以 https://open.feishu.cn/open-apis/bot/v2/hook/ 开头"; exit 1 ;;
esac
[ -n "$secret" ] || { echo "签名密钥不能为空"; exit 1; }
[ ! -f feishu.env ] || cp -p feishu.env feishu.env.old
printf 'FEISHU_WEBHOOK=%s\nFEISHU_SECRET=%s\n' "$webhook" "$secret" > feishu.env
if ! python3 monitor/monitor.py test 2> monitor-test.log; then
  tail -1 monitor-test.log
  if [ -f feishu.env.old ]; then mv feishu.env.old feishu.env; else rm feishu.env; fi
  echo "测试消息发送失败，配置没有保存"; exit 1
fi
rm -f feishu.env.old monitor-test.log
install -m 644 monitor/cron /etc/cron.d/analytics-monitor
echo "完成：群里应已收到测试消息，日报和告警已开启"
