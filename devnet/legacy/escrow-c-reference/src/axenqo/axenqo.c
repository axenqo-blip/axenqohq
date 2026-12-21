#include <solana_sdk.h>
// State is layout-stable: version, buyer, seller, creation slot.
#define SIZE 73
uint64_t entrypoint(const uint8_t *input) {
    SolAccountInfo a[4];
    SolParameters p = {.ka=a};
    if (!sol_deserialize(input,&p,4) || p.ka_num!=4 || (p.data_len!=1 && p.data_len!=33)) return ERROR_INVALID_ARGUMENT;
    SolAccountInfo *vault=&a[0], *actor=&a[1], *recipient=&a[2];
    if (!actor->is_signer || !vault->is_writable || vault->data_len!=SIZE ||
        !SolPubkey_same(vault->owner,p.program_id) || SolPubkey_same(vault->key,actor->key) ||
        SolPubkey_same(vault->key,recipient->key)) return ERROR_INVALID_ACCOUNT_DATA;
    uint8_t *state=vault->data;
    const uint8_t clock_key[32]={6,167,213,23,24,199,116,201,40,86,99,152,105,29,94,182,139,94,184,163,155,75,109,92,115,85,91,33,0,0,0,0};
    if(sol_memcmp(a[3].key,clock_key,32)!=0 || a[3].data_len<8) return ERROR_INVALID_ARGUMENT;
    uint64_t current_slot;
    sol_memcpy(&current_slot,a[3].data,8);
    if(p.data[0]==0) {
        SolBytes seeds[3]={{(const uint8_t*)actor->key,32},{p.data+1,32},{(const uint8_t*)p.program_id,32}};
        uint8_t derived[32];
        if(p.data_len!=33 || sol_sha256(seeds,3,derived)!=0 || sol_memcmp(derived,vault->key,32)!=0 || state[0]!=0 || SolPubkey_same(actor->key,recipient->key)) return ERROR_INVALID_ARGUMENT;
        state[0]=1;
        sol_memcpy(state+1,actor->key,32);
        sol_memcpy(state+33,recipient->key,32);
        sol_memcpy(state+65,&current_slot,8);
        return SUCCESS;
    }
    if(state[0]!=1 || !recipient->is_writable) return ERROR_INVALID_ACCOUNT_DATA;
    bool buyer=sol_memcmp(state+1,actor->key,32)==0;
    bool seller=sol_memcmp(state+33,actor->key,32)==0;
    uint64_t slot;
    sol_memcpy(&slot,state+65,8);
    bool release=p.data[0]==1 && buyer && sol_memcmp(state+33,recipient->key,32)==0;
    bool refund=p.data[0]==2 && (seller || (buyer && current_slot>=slot+1512000)) && sol_memcmp(state+1,recipient->key,32)==0;
    if(!release && !refund) return ERROR_INVALID_ARGUMENT;
    const uint64_t reward=10000000;
    if(*vault->lamports<reward || UINT64_MAX-*recipient->lamports<reward) return ERROR_INVALID_ARGUMENT;
    state[0]=2;
    *recipient->lamports+=reward;
    *vault->lamports-=reward;
    return SUCCESS;
}


