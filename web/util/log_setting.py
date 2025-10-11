import logging

def setup_logging():
    # 创建一个日志记录器
    logger = logging.getLogger(__name__)

    # 如果日志记录器已经有处理器，则直接返回，避免重复添加
    if logger.hasHandlers():
        return logger

    # 设置日志级别为INFO
    logger.setLevel(logging.INFO)

    # 创建一个处理器，这里选择输出到控制台
    console_handler = logging.StreamHandler()

    # 定义日志格式，包括模块名和函数名
    formatter = logging.Formatter('-----%(filename)s------%(funcName)s-----"%(message)s"')
    console_handler.setFormatter(formatter)

    # 将处理器添加到日志记录器中
    logger.addHandler(console_handler)

    # 抑制第三方库的详细日志
    logging.getLogger("openai").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    
    return logger