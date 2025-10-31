import logging

def setup_logging():
    # 创建一个日志记录器
    logger = logging.getLogger(__name__)

    # 如果日志记录器已经有处理器，则直接返回，避免重复添加
    if logger.hasHandlers():
        return logger

    # 设置日志级别（这里是 DEBUG，你可以根据需要调整为其他级别）
    logger.setLevel(logging.DEBUG)

    # 创建一个处理器，这里选择输出到控制台
    console_handler = logging.StreamHandler()

    # 定义日志格式，包括模块名和函数名
    formatter = logging.Formatter('-----%(filename)s------%(funcName)s-----"%(message)s"')
    console_handler.setFormatter(formatter)

    # 将处理器添加到日志记录器中
    logger.addHandler(console_handler)

    
    return logger