
# SteamProfileWorkshop

## 项目内容

本项目用于将视频/GIF 转换为可放入 Steam 主页创意工坊的 5 个小 GIF 图片。
整体流程参考：
https://steamcommunity.com/sharedfiles/filedetails/?id=3410802985

## 使用方法

### 1. 使用 uv 管理依赖

- 创建虚拟环境：
	uv venv --python 3.12 --seed
- 激活虚拟环境：
	source ./.venv/bin/activate
- 安装依赖：
	uv pip install -r requirements.txt

### 2. 运行

直接运行：
python main.py -i ./data/1.mp4

## Contributions

Please refer to github issues.

## TODO List:

- 目前没有进行GIF文件大小的校验，steam应该限制了单个文件最大5MB
- 支持GIF直接输入
- 支持GIF压缩