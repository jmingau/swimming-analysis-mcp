/*
 Navicat Premium Dump SQL

 Source Server         : app01-insectau-aliyun
 Source Server Type    : PostgreSQL
 Source Server Version : 170006 (170006)
 Source Host           : 8.138.172.127:15432
 Source Catalog        : swimming_db
 Source Schema         : processed_data

 Target Server Type    : PostgreSQL
 Target Server Version : 170006 (170006)
 File Encoding         : 65001

 Date: 04/02/2026 14:02:17
*/


-- ----------------------------
-- Type structure for difficulty_enum
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."difficulty_enum";
CREATE TYPE "processed_data"."difficulty_enum" AS ENUM (
  '初级',
  '中级',
  '高级'
);
ALTER TYPE "processed_data"."difficulty_enum" OWNER TO "postgres";

-- ----------------------------
-- Type structure for enum_pool_length
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."enum_pool_length";
CREATE TYPE "processed_data"."enum_pool_length" AS ENUM (
  '25m',
  '50m'
);
ALTER TYPE "processed_data"."enum_pool_length" OWNER TO "postgres";

-- ----------------------------
-- Type structure for enum_segment_type
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."enum_segment_type";
CREATE TYPE "processed_data"."enum_segment_type" AS ENUM (
  '基本',
  '聚合'
);
ALTER TYPE "processed_data"."enum_segment_type" OWNER TO "postgres";

-- ----------------------------
-- Type structure for heart_zone_enum
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."heart_zone_enum";
CREATE TYPE "processed_data"."heart_zone_enum" AS ENUM (
  '主动恢复区',
  '有氧耐力区',
  '有氧动力区',
  '无氧耐力区',
  '极限无氧区'
);
ALTER TYPE "processed_data"."heart_zone_enum" OWNER TO "postgres";

-- ----------------------------
-- Type structure for intensity_enum
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."intensity_enum";
CREATE TYPE "processed_data"."intensity_enum" AS ENUM (
  '低',
  '中低',
  '中',
  '中高',
  '高'
);
ALTER TYPE "processed_data"."intensity_enum" OWNER TO "postgres";

-- ----------------------------
-- Type structure for purpose_enum
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."purpose_enum";
CREATE TYPE "processed_data"."purpose_enum" AS ENUM (
  '耐力',
  '速度',
  '技术',
  '恢复',
  '力量',
  '综合'
);
ALTER TYPE "processed_data"."purpose_enum" OWNER TO "postgres";

-- ----------------------------
-- Type structure for season_enum
-- ----------------------------
DROP TYPE IF EXISTS "processed_data"."season_enum";
CREATE TYPE "processed_data"."season_enum" AS ENUM (
  '春季',
  '夏季',
  '秋季',
  '冬季'
);
ALTER TYPE "processed_data"."season_enum" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for dim_date_date_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."dim_date_date_id_seq";
CREATE SEQUENCE "processed_data"."dim_date_date_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."dim_date_date_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for dim_pools_pool_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."dim_pools_pool_id_seq";
CREATE SEQUENCE "processed_data"."dim_pools_pool_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."dim_pools_pool_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for dim_swim_combinations_combination_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."dim_swim_combinations_combination_id_seq";
CREATE SEQUENCE "processed_data"."dim_swim_combinations_combination_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."dim_swim_combinations_combination_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for dim_training_types_training_type_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."dim_training_types_training_type_id_seq";
CREATE SEQUENCE "processed_data"."dim_training_types_training_type_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."dim_training_types_training_type_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for fact_heart_rate_zone_zone_record_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."fact_heart_rate_zone_zone_record_id_seq";
CREATE SEQUENCE "processed_data"."fact_heart_rate_zone_zone_record_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."fact_heart_rate_zone_zone_record_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for fact_swim_segment_segment_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."fact_swim_segment_segment_id_seq";
CREATE SEQUENCE "processed_data"."fact_swim_segment_segment_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."fact_swim_segment_segment_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for fact_swim_training_training_record_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."fact_swim_training_training_record_id_seq";
CREATE SEQUENCE "processed_data"."fact_swim_training_training_record_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."fact_swim_training_training_record_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for heart_rate_zones_zone_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "processed_data"."heart_rate_zones_zone_id_seq";
CREATE SEQUENCE "processed_data"."heart_rate_zones_zone_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "processed_data"."heart_rate_zones_zone_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_date
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_date";
CREATE TABLE "processed_data"."dim_date" (
  "date_id" int4 NOT NULL DEFAULT nextval('"processed_data".dim_date_date_id_seq'::regclass),
  "full_date" date NOT NULL,
  "year" int2 NOT NULL,
  "quarter" int2 NOT NULL,
  "month" int2 NOT NULL,
  "month_name" varchar(10) COLLATE "pg_catalog"."default" NOT NULL,
  "week_of_year" int2 NOT NULL,
  "day_of_month" int2 NOT NULL,
  "day_of_week" int2 NOT NULL,
  "weekday_name" varchar(10) COLLATE "pg_catalog"."default" NOT NULL,
  "is_weekend" bool NOT NULL,
  "season" "processed_data"."season_enum",
  "training_phase" varchar(20) COLLATE "pg_catalog"."default",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_date" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_pools
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_pools";
CREATE TABLE "processed_data"."dim_pools" (
  "pool_id" int4 NOT NULL DEFAULT nextval('"processed_data".dim_pools_pool_id_seq'::regclass),
  "pool_name" varchar(100) COLLATE "pg_catalog"."default" NOT NULL,
  "pool_length" int2 NOT NULL,
  "swolf_conversion_factor" float4 DEFAULT 1.0,
  "typical_water_temp_min" int2,
  "typical_water_temp_max" int2,
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_pools" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_swim_combinations
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_swim_combinations";
CREATE TABLE "processed_data"."dim_swim_combinations" (
  "combination_id" int4 NOT NULL DEFAULT nextval('"processed_data".dim_swim_combinations_combination_id_seq'::regclass),
  "combination_name" varchar(50) COLLATE "pg_catalog"."default" NOT NULL,
  "description" varchar(200) COLLATE "pg_catalog"."default",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_swim_combinations" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_swim_styles
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_swim_styles";
CREATE TABLE "processed_data"."dim_swim_styles" (
  "style_id" varchar(20) COLLATE "pg_catalog"."default" NOT NULL,
  "style_name" varchar(20) COLLATE "pg_catalog"."default" NOT NULL,
  "standard_stroke_distance" int2,
  "min_standard_stroke_rate" int2,
  "max_standard_stroke_rate" int2,
  "min_standard_heart_rate" int2,
  "max_standard_heart_rate" int2,
  "technical_description" varchar(250) COLLATE "pg_catalog"."default",
  "difficulty_level" "processed_data"."difficulty_enum",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_swim_styles" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_training_types
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_training_types";
CREATE TABLE "processed_data"."dim_training_types" (
  "training_type_id" int4 NOT NULL DEFAULT nextval('"processed_data".dim_training_types_training_type_id_seq'::regclass),
  "training_type_name" varchar(50) COLLATE "pg_catalog"."default" NOT NULL,
  "training_purpose" "processed_data"."purpose_enum",
  "standard_rest_time" interval(6),
  "intensity_level" "processed_data"."intensity_enum",
  "target_heart_rate_range" varchar(100) COLLATE "pg_catalog"."default",
  "typical_distance_range" varchar(100) COLLATE "pg_catalog"."default",
  "description" varchar(250) COLLATE "pg_catalog"."default",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_training_types" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for fact_heart_rate_zone
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."fact_heart_rate_zone";
CREATE TABLE "processed_data"."fact_heart_rate_zone" (
  "zone_record_id" int4 NOT NULL DEFAULT nextval('"processed_data".fact_heart_rate_zone_zone_record_id_seq'::regclass),
  "training_record_id" char(14) COLLATE "pg_catalog"."default" NOT NULL,
  "heart_rate_zone_type" "processed_data"."heart_zone_enum" NOT NULL,
  "zone_time_percentage" int2 NOT NULL,
  "zone_cumulative_time_seconds" int2 NOT NULL,
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."fact_heart_rate_zone" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for fact_swim_segment
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."fact_swim_segment";
CREATE TABLE "processed_data"."fact_swim_segment" (
  "segment_id" int4 NOT NULL DEFAULT nextval('"processed_data".fact_swim_segment_segment_id_seq'::regclass),
  "training_record_id" char(14) COLLATE "pg_catalog"."default" NOT NULL,
  "segment_number" int4 NOT NULL,
  "segment_type" "processed_data"."enum_segment_type",
  "segment_style_id" varchar(20) COLLATE "pg_catalog"."default" NOT NULL DEFAULT '0'::character varying,
  "segment_distance_meters" int2 NOT NULL,
  "segment_duration_seconds" float4 NOT NULL,
  "segment_pace_seconds_per_100m" float4,
  "segment_swolf" int2,
  "segment_avg_heart_rate" int2,
  "segment_max_heart_rate" int2,
  "segment_stroke_rate" int2,
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."fact_swim_segment" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for fact_swim_training
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."fact_swim_training";
CREATE TABLE "processed_data"."fact_swim_training" (
  "training_record_id" char(14) COLLATE "pg_catalog"."default" NOT NULL,
  "date_id" int4 NOT NULL DEFAULT 0,
  "training_type_id" int4 NOT NULL DEFAULT 0,
  "style_id" varchar(20) COLLATE "pg_catalog"."default" NOT NULL DEFAULT '0'::character varying,
  "combination_style_id" int4 NOT NULL DEFAULT 0,
  "distance_meters" int4 NOT NULL,
  "total_duration_seconds" float4 NOT NULL,
  "avg_pace_seconds_per_100m" float4,
  "swolf_raw" int2,
  "swolf_normalized_25m" int2,
  "avg_heart_rate" int2,
  "max_heart_rate" int2,
  "min_heart_rate" int2,
  "stroke_count" int2,
  "stroke_rate" int2,
  "stroke_distance" int2,
  "calories_burned" int2,
  "water_temperature" int2,
  "moving_time_seconds" float4,
  "rest_time_seconds" float4,
  "tss_seconds" int2,
  "epoc" int2,
  "pte" float4,
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP,
  "updated_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP,
  "pool_length" "processed_data"."enum_pool_length" NOT NULL
)
;
ALTER TABLE "processed_data"."fact_swim_training" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for dim_heart_rate_zones
-- ----------------------------
DROP TABLE IF EXISTS "processed_data"."dim_heart_rate_zones";
CREATE TABLE "processed_data"."dim_heart_rate_zones" (
  "zone_id" int4 NOT NULL DEFAULT nextval('"processed_data".heart_rate_zones_zone_id_seq'::regclass),
  "zone_name" "processed_data"."heart_zone_enum" NOT NULL,
  "heart_rate_min" int2 DEFAULT 0,
  "heart_rate_max" int2 DEFAULT 999,
  "description" varchar(100) COLLATE "pg_catalog"."default",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "processed_data"."dim_heart_rate_zones" OWNER TO "swimming_coach";

-- ----------------------------
-- Function structure for populate_date_dimension
-- ----------------------------
DROP FUNCTION IF EXISTS "processed_data"."populate_date_dimension"("start_date" date, "end_date" date);
CREATE FUNCTION "processed_data"."populate_date_dimension"("start_date" date, "end_date" date)
  RETURNS "pg_catalog"."void" AS $BODY$
DECLARE
    now_date DATE := start_date;
    season_text processed_data.season_enum;
    weekday_num INTEGER;
BEGIN
    WHILE now_date <= end_date LOOP
        -- 判断季节
        IF EXTRACT(MONTH FROM now_date) IN (3,4,5) THEN
            season_text := '春季';
        ELSIF EXTRACT(MONTH FROM now_date) IN (6,7,8) THEN
            season_text := '夏季';
        ELSIF EXTRACT(MONTH FROM now_date) IN (9,10,11) THEN
            season_text := '秋季';
        ELSE
            season_text := '冬季';
        END IF;
        
        -- 获取星期几
        weekday_num := EXTRACT(ISODOW FROM now_date);
        
        -- 插入数据
        INSERT INTO dim_date (full_date, year, quarter, month, month_name, 
                             week_of_year, day_of_month, day_of_week, weekday_name,
                             is_weekend, season)
        VALUES (
            now_date,
            EXTRACT(YEAR FROM now_date),
            EXTRACT(QUARTER FROM now_date),
            EXTRACT(MONTH FROM now_date),
            TO_CHAR(now_date, 'Month'),
            EXTRACT(WEEK FROM now_date),
            EXTRACT(DAY FROM now_date),
            weekday_num,
            CASE weekday_num 
                WHEN 1 THEN '星期一' WHEN 2 THEN '星期二' WHEN 3 THEN '星期三'
                WHEN 4 THEN '星期四' WHEN 5 THEN '星期五' WHEN 6 THEN '星期六' 
                WHEN 7 THEN '星期日' END,
            weekday_num IN (6, 7),  -- 周六、周日为周末
            season_text
        )
        ON CONFLICT (full_date) DO NOTHING;
        
        now_date := now_date + 1;
    END LOOP;
END;
$BODY$
  LANGUAGE plpgsql VOLATILE
  COST 100;
ALTER FUNCTION "processed_data"."populate_date_dimension"("start_date" date, "end_date" date) OWNER TO "postgres";

-- ----------------------------
-- Function structure for update_updated_at_column
-- ----------------------------
DROP FUNCTION IF EXISTS "processed_data"."update_updated_at_column"();
CREATE FUNCTION "processed_data"."update_updated_at_column"()
  RETURNS "pg_catalog"."trigger" AS $BODY$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$BODY$
  LANGUAGE plpgsql VOLATILE
  COST 100;
ALTER FUNCTION "processed_data"."update_updated_at_column"() OWNER TO "postgres";

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."dim_date_date_id_seq"
OWNED BY "processed_data"."dim_date"."date_id";
SELECT setval('"processed_data"."dim_date_date_id_seq"', 1461, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."dim_pools_pool_id_seq"
OWNED BY "processed_data"."dim_pools"."pool_id";
SELECT setval('"processed_data"."dim_pools_pool_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."dim_swim_combinations_combination_id_seq"
OWNED BY "processed_data"."dim_swim_combinations"."combination_id";
SELECT setval('"processed_data"."dim_swim_combinations_combination_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."dim_training_types_training_type_id_seq"
OWNED BY "processed_data"."dim_training_types"."training_type_id";
SELECT setval('"processed_data"."dim_training_types_training_type_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."fact_heart_rate_zone_zone_record_id_seq"
OWNED BY "processed_data"."fact_heart_rate_zone"."zone_record_id";
SELECT setval('"processed_data"."fact_heart_rate_zone_zone_record_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."fact_swim_segment_segment_id_seq"
OWNED BY "processed_data"."fact_swim_segment"."segment_id";
SELECT setval('"processed_data"."fact_swim_segment_segment_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."fact_swim_training_training_record_id_seq"
OWNED BY "processed_data"."fact_swim_training"."training_record_id";
SELECT setval('"processed_data"."fact_swim_training_training_record_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "processed_data"."heart_rate_zones_zone_id_seq"
OWNED BY "processed_data"."heart_rate_zones"."zone_id";
SELECT setval('"processed_data"."heart_rate_zones_zone_id_seq"', 5, true);

-- ----------------------------
-- Uniques structure for table dim_date
-- ----------------------------
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_full_date_key" UNIQUE ("full_date");

-- ----------------------------
-- Checks structure for table dim_date
-- ----------------------------
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_week_of_year_check" CHECK (week_of_year >= 1 AND week_of_year <= 53);
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_quarter_check" CHECK (quarter >= 1 AND quarter <= 4);
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_day_of_week_check" CHECK (day_of_week >= 1 AND day_of_week <= 7);
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_day_of_month_check" CHECK (day_of_month >= 1 AND day_of_month <= 31);
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_month_check" CHECK (month >= 1 AND month <= 12);

-- ----------------------------
-- Primary Key structure for table dim_date
-- ----------------------------
ALTER TABLE "processed_data"."dim_date" ADD CONSTRAINT "dim_date_pkey" PRIMARY KEY ("date_id");

-- ----------------------------
-- Checks structure for table dim_pools
-- ----------------------------
ALTER TABLE "processed_data"."dim_pools" ADD CONSTRAINT "dim_pools_pool_length_check" CHECK (pool_length = ANY (ARRAY[25, 50]));

-- ----------------------------
-- Primary Key structure for table dim_pools
-- ----------------------------
ALTER TABLE "processed_data"."dim_pools" ADD CONSTRAINT "dim_pools_pkey" PRIMARY KEY ("pool_id");

-- ----------------------------
-- Primary Key structure for table dim_swim_combinations
-- ----------------------------
ALTER TABLE "processed_data"."dim_swim_combinations" ADD CONSTRAINT "dim_swim_combinations_pkey" PRIMARY KEY ("combination_id");

-- ----------------------------
-- Uniques structure for table dim_swim_styles
-- ----------------------------
ALTER TABLE "processed_data"."dim_swim_styles" ADD CONSTRAINT "dim_swim_styles_style_name_key" UNIQUE ("style_name");

-- ----------------------------
-- Primary Key structure for table dim_swim_styles
-- ----------------------------
ALTER TABLE "processed_data"."dim_swim_styles" ADD CONSTRAINT "dim_swim_styles_pkey" PRIMARY KEY ("style_id");

-- ----------------------------
-- Uniques structure for table dim_training_types
-- ----------------------------
ALTER TABLE "processed_data"."dim_training_types" ADD CONSTRAINT "dim_training_types_training_type_name_key" UNIQUE ("training_type_name");

-- ----------------------------
-- Primary Key structure for table dim_training_types
-- ----------------------------
ALTER TABLE "processed_data"."dim_training_types" ADD CONSTRAINT "dim_training_types_pkey" PRIMARY KEY ("training_type_id");

-- ----------------------------
-- Checks structure for table fact_heart_rate_zone
-- ----------------------------
ALTER TABLE "processed_data"."fact_heart_rate_zone" ADD CONSTRAINT "chk_zone_percentage" CHECK (zone_time_percentage >= 0 AND zone_time_percentage <= 100);
ALTER TABLE "processed_data"."fact_heart_rate_zone" ADD CONSTRAINT "chk_zone_time" CHECK (zone_cumulative_time_seconds >= 0);

-- ----------------------------
-- Primary Key structure for table fact_heart_rate_zone
-- ----------------------------
ALTER TABLE "processed_data"."fact_heart_rate_zone" ADD CONSTRAINT "fact_heart_rate_zone_pkey" PRIMARY KEY ("zone_record_id");

-- ----------------------------
-- Checks structure for table fact_swim_segment
-- ----------------------------
ALTER TABLE "processed_data"."fact_swim_segment" ADD CONSTRAINT "chk_segment_distance" CHECK (segment_distance_meters > 0);
ALTER TABLE "processed_data"."fact_swim_segment" ADD CONSTRAINT "chk_segment_duration" CHECK (segment_duration_seconds > 0::double precision);
ALTER TABLE "processed_data"."fact_swim_segment" ADD CONSTRAINT "chk_segment_number" CHECK (segment_number > 0);

-- ----------------------------
-- Primary Key structure for table fact_swim_segment
-- ----------------------------
ALTER TABLE "processed_data"."fact_swim_segment" ADD CONSTRAINT "fact_swim_segment_pkey" PRIMARY KEY ("segment_id");

-- ----------------------------
-- Indexes structure for table fact_swim_training
-- ----------------------------
CREATE INDEX "idx_date" ON "processed_data"."fact_swim_training" USING btree (
  "date_id" "pg_catalog"."int4_ops" ASC NULLS LAST
);

-- ----------------------------
-- Triggers structure for table fact_swim_training
-- ----------------------------
CREATE TRIGGER "update_swim_training_updated_at" BEFORE UPDATE ON "processed_data"."fact_swim_training"
FOR EACH ROW
EXECUTE PROCEDURE "processed_data"."update_updated_at_column"();

-- ----------------------------
-- Checks structure for table fact_swim_training
-- ----------------------------
ALTER TABLE "processed_data"."fact_swim_training" ADD CONSTRAINT "chk_distance" CHECK (distance_meters > 0);
ALTER TABLE "processed_data"."fact_swim_training" ADD CONSTRAINT "chk_duration" CHECK (total_duration_seconds > 0::double precision);
ALTER TABLE "processed_data"."fact_swim_training" ADD CONSTRAINT "chk_heart_rate" CHECK (min_heart_rate <= avg_heart_rate AND avg_heart_rate <= max_heart_rate AND min_heart_rate >= 40 AND max_heart_rate <= 220);
ALTER TABLE "processed_data"."fact_swim_training" ADD CONSTRAINT "chk_temperature" CHECK (water_temperature >= 10 AND water_temperature <= 40);

-- ----------------------------
-- Primary Key structure for table fact_swim_training
-- ----------------------------
ALTER TABLE "processed_data"."fact_swim_training" ADD CONSTRAINT "fact_swim_training_pkey" PRIMARY KEY ("training_record_id");

-- ----------------------------
-- Primary Key structure for table heart_rate_zones
-- ----------------------------
ALTER TABLE "processed_data"."heart_rate_zones" ADD CONSTRAINT "heart_rate_zones_pkey" PRIMARY KEY ("zone_id");

-- ----------------------------
-- Foreign Keys structure for table fact_heart_rate_zone
-- ----------------------------
ALTER TABLE "processed_data"."fact_heart_rate_zone" ADD CONSTRAINT "fk_heart_training_id" FOREIGN KEY ("training_record_id") REFERENCES "processed_data"."fact_swim_training" ("training_record_id") ON DELETE RESTRICT ON UPDATE NO ACTION;

-- ----------------------------
-- Foreign Keys structure for table fact_swim_segment
-- ----------------------------
ALTER TABLE "processed_data"."fact_swim_segment" ADD CONSTRAINT "fk_segment_training_id" FOREIGN KEY ("training_record_id") REFERENCES "processed_data"."fact_swim_training" ("training_record_id") ON DELETE RESTRICT ON UPDATE NO ACTION;
