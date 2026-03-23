import logging
import sys
import io

import nnlogging2._logging as lg


class RecordHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


class TestMetricLogger:
    class TestFn_log_metric:
        def test_log_message_without_metrics(self):
            """call `log_metric` with a message and check if the record get it"""
            logger = lg.get_metric_logger("test_log_message_without_metrics")
            handler = RecordHandler()
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)

            logger.log_metric(logging.INFO, msg="test message", metrics=[])
            assert len(handler.records) == 1
            assert handler.records[0].msg == "test message"
            assert lg.MetricLogger.metrics_key in handler.records[0].__dict__
            assert handler.records[0].__dict__[lg.MetricLogger.metrics_key] == {}

        def test_log_metrics_without_message(self):
            """call `log_metric` with metrics and check if the record get it"""
            logger = lg.get_metric_logger("test_log_metrics_without_message")
            handler = RecordHandler()
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)

            logger.update(acc=0.95)
            logger.log_metric(logging.INFO, metrics=["acc"])
            assert len(handler.records) == 1
            assert handler.records[0].msg == ""
            metrics = handler.records[0].__dict__[lg.MetricLogger.metrics_key]
            assert "acc" in metrics
            assert metrics["acc"]["attrs"]["val"] == 0.95

        def test_special_level(self):
            """call `log_metric` with a not stated level and check if it is correctly wrapped"""
            logger = lg.get_metric_logger("test_special_level")
            handler = RecordHandler()
            logger.addHandler(handler)
            logger.setLevel(5)  # Custom low level

            logger.log_metric(5, msg="special level")
            assert len(handler.records) == 1
            assert handler.records[0].levelno == 5
            assert handler.records[0].msg == "special level"


class TestContextedMetricLogger:
    class TestFn___init__:
        def test_correctly_init(self):
            """check if can be successfully initialized"""
            logger = lg.get_metric_logger("test_correctly_init")
            ctx_logger = lg.ContextedMetricLogger(logger, {"a": 1})
            assert ctx_logger.logger == logger
            assert ctx_logger._context == {"a": 1}
            assert ctx_logger._cover is False

    class TestFn_process:
        def test_covered_process(self):
            """check if _cover is True, the kwargs[context_key] can be covered"""
            logger = lg.get_metric_logger("test_covered_process")
            ctx_logger = lg.ContextedMetricLogger(logger, {"b": 2}, cover=True)
            kwargs = {"extra": {lg.ContextedMetricLogger.context_key: {"a": 1}}}
            _, new_kwargs = ctx_logger.process("msg", kwargs)
            assert new_kwargs["extra"][lg.ContextedMetricLogger.context_key] == {"b": 2}

        def test_nocover_process(self):
            """check if _cover is False, the kwargs[context_key] can be merged"""
            logger = lg.get_metric_logger("test_nocover_process")
            ctx_logger = lg.ContextedMetricLogger(logger, {"b": 2}, cover=False)
            kwargs = {"extra": {lg.ContextedMetricLogger.context_key: {"a": 1}}}
            _, new_kwargs = ctx_logger.process("msg", kwargs)
            assert new_kwargs["extra"][lg.ContextedMetricLogger.context_key] == {
                "a": 1,
                "b": 2,
            }

    class TestFn_contexted:
        def test_covered_contexted(self):
            """check if context can be further covered if cover is True"""
            logger = lg.get_metric_logger("test_covered_contexted")
            ctx_logger = lg.ContextedMetricLogger(logger, {"a": 1}, cover=True)
            new_ctx_logger = ctx_logger.contexted({"b": 2})
            assert new_ctx_logger._context == {"b": 2}
            assert new_ctx_logger._cover is True

        def test_nocover_contexted(self):
            """check if context can be further merged if cover is False"""
            logger = lg.get_metric_logger("test_nocover_contexted")
            ctx_logger = lg.ContextedMetricLogger(logger, {"a": 1}, cover=False)
            new_ctx_logger = ctx_logger.contexted({"b": 2})
            assert new_ctx_logger._context == {"a": 1, "b": 2}
            assert new_ctx_logger._cover is False


class TestAttyStreamHandler:
    class TestFn___init__:
        def test_noparam_init(self):
            handler = lg.AttyStreamHandler()
            assert handler.stream == sys.stderr
            assert isinstance(handler._use_colored_level, bool)

        def test_stream_noatty_init(self):
            """pass a non-atty stream and check"""
            stream = io.StringIO()
            # StringIO does not have isatty() that returns True
            handler = lg.AttyStreamHandler(stream)
            assert handler._use_colored_level is False

        def test_steam_isatty_init(self):
            class IsAttyStream(io.StringIO):
                def isatty(self):
                    return True

            stream = IsAttyStream()
            handler = lg.AttyStreamHandler(stream)
            assert handler._use_colored_level is True

        def test_force_colored(self):
            """test forced_colored_level"""
            stream = io.StringIO()
            handler = lg.AttyStreamHandler(stream, force_colored_level=True)
            assert handler._use_colored_level is True
            handler = lg.AttyStreamHandler(stream, force_colored_level=False)
            assert handler._use_colored_level is False

    class TestFn_format:
        def test_correctly_recycled(self):
            """check if record is cleaned after recording"""
            stream = io.StringIO()
            handler = lg.AttyStreamHandler(stream, force_colored_level=True)
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            orig_levelname = record.levelname
            handler.format(record)
            assert record.levelname == orig_levelname


class TestContextedMetricFormatter:
    class TestFn_format_context:
        def test_format(self):
            """give a record that got some context to format and check"""
            formatter = lg.ContextedMetricFormatter(
                ctxfmt="%(contextname)s:%(context)s", ctxdelim=","
            )
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            setattr(
                record, lg.ContextedMetricLogger.context_key, {"c1": "v1", "c2": "v2"}
            )
            formatted = formatter.format_context(record)
            assert formatted == "c1:v1,c2:v2"

        def test_noformat(self):
            """give a record that got no context to format and check"""
            formatter = lg.ContextedMetricFormatter()
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            formatted = formatter.format_context(record)
            assert formatted == ""

    class TestFn_format_metrics:
        def test_format(self):
            """give a record that got some metrics to format and check"""
            formatter = lg.ContextedMetricFormatter(
                metfmt="[%(metricname)s=%(val).2f]", metdelim=";"
            )
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            metrics_data = {
                "m1": {"attrs": {"val": 1.234}, "fmtstr": None},
                "m2": {
                    "attrs": {"val": 5.678},
                    "fmtstr": "%(metricname)s is %(val).1f",
                },
            }
            setattr(record, lg.MetricLogger.metrics_key, metrics_data)
            formatted = formatter.format_metrics(record)
            assert formatted == "[m1=1.23];m2 is 5.7"

        def test_noformat(self):
            """give a record that got no metric to format and check"""
            formatter = lg.ContextedMetricFormatter()
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            formatted = formatter.format_metrics(record)
            assert formatted == ""

    class TestFn_format:
        def test_correctly_recycled(self):
            """check if record is cleaned after formatting"""
            formatter = lg.ContextedMetricFormatter(
                "%(message)s %(context_ext)s %(metrics_ext)s"
            )
            record = logging.LogRecord(
                "name", logging.INFO, "pathname", 1, "msg", None, None
            )
            setattr(record, lg.ContextedMetricLogger.context_key, {"c": "v"})
            setattr(
                record,
                lg.MetricLogger.metrics_key,
                {"m": {"attrs": {"val": 1.0}, "fmtstr": None}},
            )

            formatter.format(record)
            assert not hasattr(record, "context_ext")
            assert not hasattr(record, "metrics_ext")
