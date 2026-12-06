SELECT
    standard_types.*,
    CAST(JSON_OBJECT(
        'connection_id', CONNECTION_ID(),
        'session_time_zone', @@session.time_zone,
        'system_time_zone', @@system_time_zone,
        'fixture_offset_seconds', TIMESTAMPDIFF(
            SECOND,
            TIMESTAMPADD(
                MICROSECOND,
                CAST(UNIX_TIMESTAMP(standard_types.test_timestamp) * 1000000 AS SIGNED),
                CAST('1970-01-01 00:00:00.000000' AS DATETIME(6))
            ),
            CAST(standard_types.test_timestamp AS DATETIME(6))
        )
    ) AS CHAR(256)) AS ssis_source_session
FROM migration_test.standard_types;
