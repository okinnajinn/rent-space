CREATE TABLE roles(id bigserial PRIMARY KEY, name varchar(30) UNIQUE NOT NULL);
INSERT INTO roles(name) VALUES ('Пользователь'),('Менеджер'),('Администратор');
CREATE TABLE users(id bigserial PRIMARY KEY, role_id bigint NOT NULL REFERENCES roles,
 login varchar(64) UNIQUE NOT NULL,password_hash text NOT NULL,is_active boolean NOT NULL DEFAULT true, version integer NOT NULL DEFAULT 1);
CREATE TABLE audit_logs(id bigserial PRIMARY KEY,user_id bigint REFERENCES users,action text NOT NULL, entity text NOT NULL,entity_id bigint,created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE premises(id bigserial PRIMARY KEY,number varchar(20) UNIQUE NOT NULL,floor integer NOT NULL,
 area numeric(10,2) NOT NULL CHECK(area>0),rate numeric(12,2) NOT NULL CHECK(rate>0),
 state varchar(20) NOT NULL CHECK(state IN ('Доступно','Ремонт','Архив')));
CREATE TABLE tenants(id bigserial PRIMARY KEY,name varchar(200) NOT NULL,inn varchar(12) UNIQUE NOT NULL CHECK(inn ~ '^[0-9]{10}([0-9]{2})?$'),
 phone varchar(30),email varchar(254),archived boolean NOT NULL DEFAULT false);
CREATE TABLE lease_contracts(id bigserial PRIMARY KEY,number varchar(30) UNIQUE NOT NULL,
 premise_id bigint NOT NULL REFERENCES premises,tenant_id bigint NOT NULL REFERENCES tenants,
 start_date date NOT NULL,end_date date NOT NULL CHECK(end_date>start_date),original_end_date date NOT NULL CHECK(original_end_date>=end_date),
 previous_id bigint UNIQUE REFERENCES lease_contracts,
 area_snapshot numeric(10,2) NOT NULL CHECK(area_snapshot>0),rate numeric(12,2) NOT NULL CHECK(rate>0),
 state varchar(20) NOT NULL DEFAULT 'Оформлен' CHECK(state IN ('Черновик','Оформлен','Отменен')),
 EXCLUDE USING gist (int8range(premise_id,premise_id,'[]') WITH &&,daterange(start_date,end_date,'[)') WITH &&) WHERE (state='Оформлен'));
CREATE TABLE accruals(id bigserial PRIMARY KEY,contract_id bigint NOT NULL REFERENCES lease_contracts,
 period date NOT NULL CHECK(extract(day from period)=1),due_date date NOT NULL,amount numeric(14,2) NOT NULL CHECK(amount>0),
 area_snapshot numeric(10,2) NOT NULL CHECK(area_snapshot>0),rate numeric(12,2) NOT NULL CHECK(rate>0),
 days integer NOT NULL CHECK(days BETWEEN 1 AND month_days),month_days integer NOT NULL CHECK(month_days BETWEEN 28 AND 31), UNIQUE(contract_id,period));
CREATE TABLE payments(id bigserial PRIMARY KEY,accrual_id bigint NOT NULL REFERENCES accruals, paid_at date NOT NULL, amount numeric(14,2) NOT NULL CHECK(amount>0));
CREATE INDEX lease_period ON lease_contracts(premise_id,start_date,end_date);
CREATE INDEX lease_tenant ON lease_contracts(tenant_id);
CREATE INDEX payment_date ON payments(accrual_id,paid_at);
CREATE INDEX accrual_period ON accruals(period);
CREATE INDEX premise_floor ON premises(floor,state);
