
import logging

logger = logging.getLogger(__name__)


def changeGIFByte(input_path: str | list[str]) -> None:
	if isinstance(input_path, str):
		paths = [input_path]
	else:
		paths = list(input_path)

	for path in paths:
		try:
			with open(path, "r+b") as file:
				file.seek(0, 2)
				file_size = file.tell()
				if file_size == 0:
					logger.warning("文件为空，跳过：%s", path)
					continue

				file.seek(-1, 2)
				last_byte = file.read(1)
				if last_byte == b"\x3b":
					logger.info("检测到结束字节 0x3B，已修改为 0x21：%s", path)
					file.seek(-1, 2)
					file.write(b"\x21")
				else:
					logger.debug("最后一字节为 0x%s，未修改：%s", last_byte.hex(), path)
		except FileNotFoundError:
			logger.error("文件不存在：%s", path)
		except OSError as exc:
			logger.error("处理文件失败：%s，错误：%s", path, exc)
